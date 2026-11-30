"""Separate, concurrent TCP RPC worker process."""

import json
import logging
import os
import re
import socketserver
import uuid
from pathlib import Path

from common.tcp_framing import recv_frame, send_frame
from server import config
from server.processors.operation_catalog import PROCESSORS


def handle_request(request):
    request_id = request.get("request_id")
    if not isinstance(request_id, str) or len(request_id) > 128:
        return {"request_id": request_id, "ok": False,
                "error": {"code": "INVALID_REQUEST", "message": "request_id is invalid"}}

    job_id = request.get("job_id")
    operation = request.get("operation")
    input_file = request.get("input_file")
    if (not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id)
            or not isinstance(operation, str) or operation not in PROCESSORS
            or not isinstance(input_file, str)):
        return {"request_id": request_id, "ok": False,
                "error": {"code": "INVALID_REQUEST", "message": "RPC request fields are invalid"}}

    data_dir = config.DATA_DIR.resolve()
    job_dir = (data_dir / "jobs" / job_id).resolve()
    input_path = (data_dir / input_file).resolve()
    if (Path(input_file).is_absolute() or not input_path.is_relative_to(job_dir)
            or not job_dir.is_relative_to(data_dir / "jobs")):
        return {"request_id": request_id, "ok": False,
                "error": {"code": "INVALID_PATH", "message": "input path is not allowed"}}

    try:
        input_path = input_path.resolve(strict=True)
        if not input_path.is_file() or not input_path.is_relative_to(job_dir):
            raise ValueError("input is not a regular job file")
        result = PROCESSORS[operation](input_path)
        report_filename = f"{operation}.json"
        report_path = job_dir / report_filename
        temporary_path = job_dir / f".{report_filename}.{uuid.uuid4().hex}.tmp"
        temporary_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary_path, report_path)
        logging.info("job_id=%s event=processing_completed operation=%s", job_id, operation)
        return {"request_id": request_id, "ok": True,
                "result": result, "report_filename": report_filename}
    except UnicodeError as exc:
        logging.warning("job_id=%s event=processing_failed reason=%s", job_id, type(exc).__name__)
        return {"request_id": request_id, "ok": False,
                "error": {"code": "INVALID_ENCODING", "message": "input must be valid UTF-8"}}
    except OSError as exc:
        logging.warning("job_id=%s event=processing_failed reason=%s", job_id, type(exc).__name__)
        return {"request_id": request_id, "ok": False,
                "error": {"code": "FILE_ERROR", "message": "input or report file could not be accessed"}}
    except ValueError as exc:
        logging.warning("job_id=%s event=processing_failed reason=%s", job_id, type(exc).__name__)
        return {"request_id": request_id, "ok": False,
                "error": {"code": "PROCESSING_FAILED", "message": str(exc)[:300]}}
    except Exception:
        logging.exception("job_id=%s event=worker_error", job_id)
        return {"request_id": request_id, "ok": False,
                "error": {"code": "WORKER_ERROR", "message": "worker could not process the job"}}


class RPCHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(config.SOCKET_TIMEOUT)
        try:
            request = recv_frame(self.request, config.MAX_CONTROL_MESSAGE_SIZE)
            response = handle_request(request)
            send_frame(self.request, response, config.MAX_CONTROL_MESSAGE_SIZE)
        except (OSError, ValueError, UnicodeError) as exc:
            logging.warning("event=rpc_connection_error reason=%s", type(exc).__name__)


class RPCServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(config.DATA_DIR / "worker.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    server = RPCServer((config.RPC_HOST, config.RPC_PORT), RPCHandler)
    logging.info("event=worker_started host=%s port=%s", config.RPC_HOST, config.RPC_PORT)
    print(f"RPC Worker listening on {config.RPC_HOST}:{config.RPC_PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping RPC Worker")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
