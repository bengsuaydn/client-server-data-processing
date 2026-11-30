"""Command-line client for REST jobs and TCP file transfer."""

import argparse
import hashlib
import json
import socket
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from common.tcp_framing import recv_exact, recv_frame, send_frame
from server import config


API_BASE = f"http://{config.SERVER_HOST}:{config.API_PORT}"


def api_request(method, path, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(API_BASE + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urlopen(request, timeout=config.SOCKET_TIMEOUT) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"API request failed: {exc}") from exc


def upload_file(job_id, path):
    path = Path(path)
    contents = path.read_bytes()
    if len(contents) > config.MAX_FILE_SIZE:
        raise ValueError("input file exceeds 10 MiB")
    header = {
        "action": "UPLOAD", "job_id": job_id, "filename": path.name,
        "size": len(contents), "sha256": hashlib.sha256(contents).hexdigest(),
    }
    with socket.create_connection(
        (config.SERVER_HOST, config.FILE_PORT), timeout=config.SOCKET_TIMEOUT
    ) as connection:
        connection.settimeout(config.SOCKET_TIMEOUT)
        send_frame(connection, header, config.MAX_CONTROL_MESSAGE_SIZE)
        connection.sendall(contents)
        return recv_frame(connection, config.MAX_CONTROL_MESSAGE_SIZE)


def download_report(job_id, report_filename, output_path):
    request = {"action": "DOWNLOAD", "job_id": job_id,
               "report_filename": report_filename}
    with socket.create_connection(
        (config.SERVER_HOST, config.FILE_PORT), timeout=config.SOCKET_TIMEOUT
    ) as connection:
        connection.settimeout(config.SOCKET_TIMEOUT)
        send_frame(connection, request, config.MAX_CONTROL_MESSAGE_SIZE)
        header = recv_frame(connection, config.MAX_CONTROL_MESSAGE_SIZE)
        if not header.get("ok"):
            return header
        size = header.get("size")
        if not isinstance(size, int) or size < 0 or size > config.MAX_FILE_SIZE:
            raise ValueError("server returned an invalid report size")
        contents = recv_exact(connection, size)
    actual_digest = hashlib.sha256(contents).hexdigest()
    if actual_digest != header.get("sha256"):
        raise ValueError("downloaded report checksum does not match")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(contents)
    return {"ok": True, "path": str(output_path), "size": size}


def print_response(status, payload):
    print(json.dumps({"http_status": status, **payload}, ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Client for the data processing service")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("operations", help="list supported operations")

    create_parser = commands.add_parser("create", help="create a job")
    create_parser.add_argument("--operation", required=True)
    create_parser.add_argument("--file", required=True, help="input filename (file is not uploaded yet)")

    upload_parser = commands.add_parser("upload", help="upload a job input over TCP")
    upload_parser.add_argument("job_id")
    upload_parser.add_argument("file")

    run_parser = commands.add_parser("run", help="start a READY job")
    run_parser.add_argument("job_id")

    for name in ("status", "result"):
        item = commands.add_parser(name)
        item.add_argument("job_id")

    download_parser = commands.add_parser("download", help="download a completed JSON report over TCP")
    download_parser.add_argument("job_id")
    download_parser.add_argument("report_filename")
    download_parser.add_argument("--output", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "operations":
            status, payload = api_request("GET", "/api/operations")
        elif args.command == "create":
            status, payload = api_request("POST", "/api/jobs", {
                "operation": args.operation, "filename": Path(args.file).name,
            })
        elif args.command == "upload":
            payload = upload_file(args.job_id, args.file)
            status = 200 if payload.get("ok") else 400
        elif args.command == "run":
            status, payload = api_request("POST", f"/api/jobs/{args.job_id}/run")
        elif args.command == "status":
            status, payload = api_request("GET", f"/api/jobs/{args.job_id}")
        elif args.command == "result":
            status, payload = api_request("GET", f"/api/jobs/{args.job_id}/result")
        else:
            payload = download_report(args.job_id, args.report_filename, args.output)
            status = 200 if payload.get("ok") else 400
        print_response(status, payload)
        return 0 if status < 400 else 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"client error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
