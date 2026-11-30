"""Flask REST API and TCP file transfer listeners in one process."""

import argparse
import logging
import threading
from pathlib import Path

from flask import Flask, jsonify, request
from werkzeug.exceptions import BadRequest, MethodNotAllowed, RequestEntityTooLarge

from server import config
from server.file_transfer import FileTransferServer
from server.job_registry import JobRegistry
from server.processors.operation_catalog import list_operations
from server.rpc_client import call_worker
from server.validation import OPERATIONS, validate_filename
from server.websocket_monitor import WebSocketMonitor


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTROL_MESSAGE_SIZE


def error_body(code, message):
    return {"error": {"code": code, "message": message}}


def get_registry():
    """Return the one registry shared by Flask, TCP uploads, and the monitor."""
    registry = app.config.get("registry")
    if registry is None:
        raise RuntimeError("job registry has not been initialized")
    return registry


def process_job(registry, job):
    try:
        input_file = f"jobs/{job['job_id']}/{job['filename']}"
        response = call_worker(job["job_id"], job["operation"], input_file)
        if response.get("ok"):
            registry.complete_job(job["job_id"], response["result"], response["report_filename"])
            logging.info("job_id=%s event=processing_completed", job["job_id"])
        else:
            registry.fail_job(job["job_id"], response.get(
                "error", {"code": "WORKER_ERROR", "message": "worker failed"}
            ))
            logging.warning("job_id=%s event=processing_failed", job["job_id"])
    except Exception:
        logging.exception("job_id=%s event=rpc_error", job["job_id"])
        registry.fail_job(job["job_id"], {
            "code": "WORKER_UNAVAILABLE", "message": "processing worker is unavailable"
        })


@app.get("/monitor")
def monitor_page():
    page_path = Path(__file__).resolve().parent.parent / "web" / "monitor.html"
    page = page_path.read_text(encoding="utf-8").replace(
        "__WEBSOCKET_PORT__", str(config.WEBSOCKET_PORT)
    )
    return page, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.get("/api/operations")
def operations():
    return jsonify({"operations": list_operations()})


@app.post("/api/jobs")
def create_job():
    if not request.is_json:
        return jsonify(error_body("INVALID_JSON", "request body must be JSON")), 400
    try:
        payload = request.get_json()
    except BadRequest:
        return jsonify(error_body("INVALID_JSON", "request body must be valid JSON")), 400
    if not isinstance(payload, dict):
        return jsonify(error_body("INVALID_JSON", "request body must be a JSON object")), 400

    operation = payload.get("operation")
    filename = payload.get("filename")
    if not isinstance(operation, str) or operation not in OPERATIONS:
        return jsonify(error_body("INVALID_OPERATION", "operation is not supported")), 400
    invalid = validate_filename(filename, operation)
    if invalid:
        return jsonify(error_body(invalid, "filename is invalid for this operation")), 400

    job = get_registry().create_job(operation, filename)
    logging.info("job_id=%s event=job_created operation=%s", job["job_id"], operation)
    return jsonify({"job_id": job["job_id"], "status": job["status"]}), 201


@app.post("/api/jobs/<job_id>/run")
def run_job(job_id):
    if request.get_data(cache=False):
        return jsonify(error_body("UNEXPECTED_BODY", "run endpoint does not accept a body")), 400

    registry = get_registry()
    job = registry.start_job(job_id)
    if job is None:
        existing = registry.get_job(job_id)
        if existing is None:
            return jsonify(error_body("JOB_NOT_FOUND", "job does not exist")), 404
        return jsonify(error_body("INVALID_JOB_STATE", "only a READY job can run once")), 409

    logging.info("job_id=%s event=processing_started", job_id)
    thread = threading.Thread(target=process_job, args=(registry, job), daemon=True)
    thread.start()
    return jsonify({"job_id": job_id, "status": "PROCESSING"}), 202


@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    job = get_registry().get_job(job_id)
    if job is None:
        return jsonify(error_body("JOB_NOT_FOUND", "job does not exist")), 404
    return jsonify(job)


@app.get("/api/jobs/<job_id>/result")
def job_result(job_id):
    job = get_registry().get_job(job_id)
    if job is None:
        return jsonify(error_body("JOB_NOT_FOUND", "job does not exist")), 404
    if job["status"] == "COMPLETED":
        return jsonify({
            "job_id": job["job_id"],
            "status": job["status"],
            "result": job["result"],
            "report_filename": job["report_filename"],
        })
    if job["status"] == "PROCESSING":
        return jsonify({"job_id": job["job_id"], "status": job["status"]}), 202
    if job["status"] == "FAILED":
        error = job.get("error") or {"code": "WORKER_ERROR", "message": "job failed"}
        return jsonify(error_body(error["code"], error["message"])), 422
    return jsonify(error_body("RESULT_NOT_READY", "job has not completed")), 409


@app.errorhandler(404)
def not_found(_error):
    return jsonify(error_body("NOT_FOUND", "endpoint does not exist")), 404


@app.errorhandler(MethodNotAllowed)
def method_not_allowed(_error):
    return jsonify(error_body("METHOD_NOT_ALLOWED", "HTTP method is not allowed for this endpoint")), 405


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify(error_body("REQUEST_TOO_LARGE", "request body exceeds 64 KiB")), 413


def main():
    parser = argparse.ArgumentParser(description="REST API and file transfer server")
    parser.add_argument(
        "--host", default=config.HOST,
        help=f"address for the API, file transfer, and monitor listeners (default: {config.HOST})",
    )
    args = parser.parse_args()
    host = args.host

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(config.DATA_DIR / "server.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    registry = JobRegistry()
    app.config["registry"] = registry
    monitor = WebSocketMonitor(
        registry, host, config.WEBSOCKET_PORT, config.WEBSOCKET_ORIGINS
    )
    registry.set_on_change(monitor.publish)
    file_server = None
    file_thread = None
    print(f"REST API listening on http://{host}:{config.API_PORT}")
    print(f"TCP file transfer listening on {host}:{config.FILE_PORT}")
    try:
        file_server = FileTransferServer((host, config.FILE_PORT), registry)
        file_thread = threading.Thread(target=file_server.serve_forever, daemon=True)
        file_thread.start()
        monitor.start()
        print(f"WebSocket monitor listening on ws://{host}:{config.WEBSOCKET_PORT}")
        print(f"Monitor page: http://{host}:{config.API_PORT}/monitor")
        app.run(host=host, port=config.API_PORT, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print("Stopping API server")
    finally:
        if file_server is not None:
            file_server.shutdown()
            file_server.server_close()
        if file_thread is not None:
            file_thread.join(timeout=2)
        monitor.stop()


if __name__ == "__main__":
    main()
