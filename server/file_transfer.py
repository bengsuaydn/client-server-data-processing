"""Concurrent TCP upload and download service, hosted by the API process."""

import hashlib
import logging
import re
import socketserver
import uuid
from pathlib import Path

from common.tcp_framing import recv_exact, recv_frame, send_frame
from server import config
from server.validation import validate_filename


def error_response(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}


class FileTransferHandler(socketserver.BaseRequestHandler):
    #It manages the operations of each TCP connection.
    def handle(self):
        """
        It starts automatically when a TCP connection is established.
         It determines whether the request is for upload or download.
        """
        self.request.settimeout(config.SOCKET_TIMEOUT)
        temporary_path = None
        reserved_job_id = None
        request = None
        upload_accepted = False
        try:
            request = recv_frame(self.request, config.MAX_CONTROL_MESSAGE_SIZE)
            action = request.get("action")
            if action == "UPLOAD":
                response, temporary_path, reserved_job_id = self.upload(request)
            elif action == "DOWNLOAD":
                response = self.download(request)
                report_path = response.pop("_path", None)
            else:
                response = error_response("INVALID_ACTION", "action must be UPLOAD or DOWNLOAD")
            if action == "UPLOAD" and not response.get("ok"):
                logging.warning("job_id=%s event=upload_rejected code=%s",
                                request.get("job_id", "-"), response["error"]["code"])
            upload_accepted = action == "UPLOAD" and response.get("ok") is True
            send_frame(self.request, response, config.MAX_CONTROL_MESSAGE_SIZE)
            if response.get("ok") and action == "DOWNLOAD" and report_path:
                self.send_report(report_path)
        except (OSError, ValueError, UnicodeError) as exc:
            logging.warning("event=file_connection_error reason=%s", type(exc).__name__)
            if request and request.get("action") == "UPLOAD" and not upload_accepted:
                logging.warning("job_id=%s event=upload_rejected reason=%s",
                                request.get("job_id", "-"), type(exc).__name__)
            if reserved_job_id:
                self.server.registry.cancel_upload(reserved_job_id)
            if temporary_path:
                temporary_path.unlink(missing_ok=True)
            try:
                send_frame(self.request, error_response("TRANSFER_FAILED", "file transfer failed"),
                           config.MAX_CONTROL_MESSAGE_SIZE)
            except OSError:
                pass

    def upload(self, request):
        """
        It verifies and receives the incoming file and saves it to the work folder.
        """
        job_id = request.get("job_id")
        filename = request.get("filename")
        size = request.get("size")
        digest = request.get("sha256")
        if (not isinstance(job_id, str) or not isinstance(filename, str)
                or not isinstance(size, int) or isinstance(size, bool)
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
            return error_response("INVALID_UPLOAD", "upload metadata is invalid"), None, None
        if size < 0 or size > config.MAX_FILE_SIZE:
            return error_response("FILE_TOO_LARGE", "file size must not exceed 10 MiB"), None, None

        job = self.server.registry.get_job(job_id)
        if job is None:
            return error_response("JOB_NOT_FOUND", "job does not exist"), None, None
        invalid = validate_filename(filename, job["operation"])
        if invalid or filename != job["filename"]:
            return error_response(invalid or "FILENAME_MISMATCH",
                                  "filename must match the job and its allowed extension"), None, None

        reserved = self.server.registry.begin_upload(job_id)
        if reserved is None:
            return error_response("INVALID_JOB_STATE", "job is not waiting for an upload"), None, None

        job_dir = config.DATA_DIR / "jobs" / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        temporary_path = job_dir / f".{uuid.uuid4().hex}.upload.part"
        try:
            contents = recv_exact(self.request, size)
            actual_digest = hashlib.sha256(contents).hexdigest()
            if actual_digest.lower() != digest.lower():
                raise ValueError("SHA-256 checksum does not match")
            temporary_path.write_bytes(contents)
            final_path = job_dir / filename
            temporary_path.replace(final_path)
            if not self.server.registry.finish_upload(job_id):
                final_path.unlink(missing_ok=True)
                raise ValueError("job state changed during upload")
            logging.info("job_id=%s event=upload_accepted size=%s", job_id, size)
            return {"ok": True, "status": "READY"}, temporary_path, job_id
        except Exception:
            self.server.registry.cancel_upload(job_id)
            temporary_path.unlink(missing_ok=True)
            raise

    def download(self, request):
        """
        It checks if the requested report is ready and prepares the download information.
        """
        job_id = request.get("job_id")
        report_filename = request.get("report_filename")
        if not isinstance(job_id, str) or not isinstance(report_filename, str):
            return error_response("INVALID_DOWNLOAD", "download metadata is invalid")
        job = self.server.registry.get_job(job_id)
        if job is None:
            return error_response("JOB_NOT_FOUND", "job does not exist")
        if job["status"] != "COMPLETED" or report_filename != job["report_filename"]:
            return error_response("REPORT_NOT_READY", "requested report is not available")
        if Path(report_filename).name != report_filename:
            return error_response("INVALID_FILENAME", "report filename is invalid")
        job_dir = (config.DATA_DIR / "jobs" / job_id).resolve()
        report_path = (job_dir / report_filename).resolve()
        if not report_path.is_relative_to(job_dir) or not report_path.is_file():
            return error_response("REPORT_NOT_FOUND", "report file does not exist")
        digest = hashlib.sha256(report_path.read_bytes()).hexdigest()
        return {"ok": True, "filename": report_filename,
                "size": report_path.stat().st_size, "sha256": digest,
                "_path": str(report_path)}

    def send_report(self, path):
        """ It sends the bytes of the report file to the client.
        """
        with open(path, "rb") as source:
            while True:
                chunk = source.read(64 * 1024)
                if not chunk:
                    break
                self.request.sendall(chunk)


class FileTransferServer(socketserver.ThreadingTCPServer):
    """ It sets up the TCP server; it routes new connections to the FileTransferHandler.
    """
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, registry):
        self.registry = registry
        super().__init__(address, FileTransferHandler)


"""
1. main() in api_server.py creates a FileTransferServer.
2. serve_forever() starts listening on this TCP server.
3. When the client connects, the server gives the connection to the FileTransferHandler.
4. handle() runs for that connection; then upload() is called if it's an upload, and download() is called if it's a download.
In other words, the FileTransferServer runs first and waits for a connection; handle() only comes into play when the client connects.
"""