"""Acceptance checks for the REST, TCP transfer, and RPC job flow."""

import hashlib
import json
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from werkzeug.serving import make_server

from common.tcp_framing import recv_frame, send_frame
from server import config


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="project03-tests-")
        cls.data_dir = Path(cls.temp_dir.name) / "data"
        cls.data_dir.mkdir()
        cls.original_config = {
            name: getattr(config, name)
            for name in (
                "HOST", "SERVER_HOST", "RPC_HOST", "API_PORT", "FILE_PORT",
                "RPC_PORT", "WEBSOCKET_PORT", "WEBSOCKET_ORIGINS", "DATA_DIR",
            )
        }
        config.HOST = "127.0.0.1"
        config.SERVER_HOST = "127.0.0.1"
        config.RPC_HOST = "127.0.0.1"
        ports = set()
        while len(ports) < 4:
            ports.add(free_port())
        config.API_PORT, config.FILE_PORT, config.RPC_PORT, config.WEBSOCKET_PORT = sorted(ports)
        config.WEBSOCKET_ORIGINS = (
            f"http://localhost:{config.API_PORT}",
            f"http://127.0.0.1:{config.API_PORT}",
        )
        config.DATA_DIR = cls.data_dir

        from server.api_server import app
        from server.file_transfer import FileTransferServer
        from server.job_registry import JobRegistry
        from server.rpc_worker import RPCHandler, RPCServer
        import client.client as client_module

        cls.app = app
        cls.client_module = client_module
        cls.original_api_base = client_module.API_BASE
        cls.registry = JobRegistry()
        cls.app.config["registry"] = cls.registry
        cls.worker = RPCServer((config.RPC_HOST, config.RPC_PORT), RPCHandler)
        cls.file_server = FileTransferServer((config.HOST, config.FILE_PORT), cls.registry)
        cls.api_server = make_server(config.HOST, config.API_PORT, cls.app, threaded=True)
        cls.servers = [cls.worker, cls.file_server]
        cls.threads = [threading.Thread(target=server.serve_forever, daemon=True)
                       for server in cls.servers]
        for thread in cls.threads:
            thread.start()
        cls.api_thread = threading.Thread(target=cls.api_server.serve_forever, daemon=True)
        cls.api_thread.start()
        cls.client_module.API_BASE = f"http://{config.SERVER_HOST}:{config.API_PORT}"

    @classmethod
    def tearDownClass(cls):
        cls.api_server.shutdown()
        cls.api_server.server_close()
        for server in cls.servers:
            server.shutdown()
            server.server_close()
        cls.api_thread.join(timeout=2)
        for thread in cls.threads:
            thread.join(timeout=2)
        cls.app.config.pop("registry", None)
        cls.client_module.API_BASE = cls.original_api_base
        for name, value in cls.original_config.items():
            setattr(config, name, value)
        cls.temp_dir.cleanup()

    def create_job(self, operation, filename, contents):
        response = self.client_module.api_request("POST", "/api/jobs", {
            "operation": operation,
            "filename": filename,
        })
        status, payload = response
        self.assertEqual(status, 201, payload)
        job_id = payload["job_id"]
        input_path = Path(self.temp_dir.name) / job_id / filename
        input_path.parent.mkdir(parents=True, exist_ok=True)
        input_path.write_bytes(contents)
        return job_id, input_path

    def upload(self, job_id, input_path):
        response = self.client_module.upload_file(job_id, input_path)
        self.assertTrue(response.get("ok"), response)
        self.assertEqual(response.get("status"), "READY")

    def start_and_wait(self, job_id):
        status, payload = self.client_module.api_request("POST", f"/api/jobs/{job_id}/run")
        self.assertEqual(status, 202, payload)
        for _ in range(100):
            status, result = self.client_module.api_request("GET", f"/api/jobs/{job_id}/result")
            if status != 202:
                return status, result
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish in time")

    def test_t01_operations_and_job_creation(self):
        status, payload = self.client_module.api_request("GET", "/api/operations")
        self.assertEqual(status, 200)
        self.assertEqual(
            {item["name"] for item in payload["operations"]},
            {"text_report", "csv_summary"},
        )
        job_id, _ = self.create_job("text_report", "sample.txt", b"hello")
        status, job = self.client_module.api_request("GET", f"/api/jobs/{job_id}")
        self.assertEqual(status, 200)
        self.assertEqual(job["status"], "WAITING_FOR_UPLOAD")

    def test_t02_tcp_upload_checks_digest_and_marks_ready(self):
        content = b"hello over tcp\n"
        job_id, input_path = self.create_job("text_report", "upload.txt", content)
        self.upload(job_id, input_path)
        stored = config.DATA_DIR / "jobs" / job_id / "upload.txt"
        self.assertEqual(stored.read_bytes(), content)
        self.assertEqual(self.registry.get_job(job_id)["status"], "READY")

    def test_t03_both_processors_run_through_rpc_worker(self):
        samples = (
            ("text_report", "sample.txt", b"hello world\n"),
            ("csv_summary", "sample.csv", b"name,score\nAda,10\nLin,20\n"),
        )
        for operation, filename, content in samples:
            with self.subTest(operation=operation):
                job_id, input_path = self.create_job(operation, filename, content)
                self.upload(job_id, input_path)
                status, result = self.start_and_wait(job_id)
                self.assertEqual(status, 200, result)
                self.assertEqual(result["status"], "COMPLETED")

    def test_t04_downloaded_report_matches_rest_result(self):
        job_id, input_path = self.create_job("text_report", "report.txt", b"one two\n")
        self.upload(job_id, input_path)
        status, result = self.start_and_wait(job_id)
        self.assertEqual(status, 200, result)
        output_path = Path(self.temp_dir.name) / f"{job_id}-report.json"
        downloaded = self.client_module.download_report(
            job_id, result["report_filename"], output_path
        )
        self.assertTrue(downloaded.get("ok"), downloaded)
        self.assertEqual(json.loads(output_path.read_text()), result["result"])

    def test_t05_invalid_requests_are_rejected_with_json_errors(self):
        response = self.app.test_client().post(
            "/api/jobs", data="{broken", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json)

        status, error = self.client_module.api_request("POST", "/api/jobs", {
            "operation": "unknown", "filename": "file.txt",
        })
        self.assertEqual(status, 400)
        self.assertIn("error", error)

        status, error = self.client_module.api_request("POST", "/api/jobs", {
            "operation": "text_report", "filename": "file.csv",
        })
        self.assertEqual(status, 400)
        self.assertIn("error", error)

        status, error = self.client_module.api_request(
            "POST", "/api/jobs/00000000000000000000000000000000/run"
        )
        self.assertEqual(status, 404)
        self.assertIn("error", error)

        job_id, _ = self.create_job("text_report", "early.txt", b"not uploaded")
        status, error = self.client_module.api_request("POST", f"/api/jobs/{job_id}/run")
        self.assertEqual(status, 409)
        self.assertIn("error", error)

        with socket.create_connection((config.HOST, config.FILE_PORT), timeout=2) as connection:
            send_frame(connection, {
                "action": "UPLOAD", "job_id": job_id, "filename": "early.txt",
                "size": config.MAX_FILE_SIZE + 1, "sha256": hashlib.sha256(b"").hexdigest(),
            }, config.MAX_CONTROL_MESSAGE_SIZE)
            response = recv_frame(connection, config.MAX_CONTROL_MESSAGE_SIZE)
        self.assertEqual(response["error"]["code"], "FILE_TOO_LARGE")

        bad_digest_content = b"bad digest"
        with socket.create_connection((config.HOST, config.FILE_PORT), timeout=2) as connection:
            send_frame(connection, {
                "action": "UPLOAD", "job_id": job_id, "filename": "early.txt",
                "size": len(bad_digest_content), "sha256": "0" * 64,
            }, config.MAX_CONTROL_MESSAGE_SIZE)
            connection.sendall(bad_digest_content)
            response = recv_frame(connection, config.MAX_CONTROL_MESSAGE_SIZE)
        self.assertFalse(response["ok"])
        self.assertEqual(self.registry.get_job(job_id)["status"], "WAITING_FOR_UPLOAD")

    def test_t06_two_jobs_process_concurrently(self):
        from server.processors.operation_catalog import PROCESSORS
        from server.processors.csv_summary import process_csv_summary
        from server.processors.text_report import process_text_report

        barrier = threading.Barrier(2)

        def wait_then_text(path):
            barrier.wait(timeout=5)
            return process_text_report(path)

        def wait_then_csv(path):
            barrier.wait(timeout=5)
            return process_csv_summary(path)

        jobs = []
        for operation, filename, content in (
            ("text_report", "parallel.txt", b"parallel text"),
            ("csv_summary", "parallel.csv", b"value\n5\n"),
        ):
            job_id, input_path = self.create_job(operation, filename, content)
            self.upload(job_id, input_path)
            jobs.append(job_id)

        with patch.dict(PROCESSORS, {
            "text_report": wait_then_text,
            "csv_summary": wait_then_csv,
        }):
            with ThreadPoolExecutor(max_workers=2) as pool:
                starts = list(pool.map(
                    lambda job_id: self.client_module.api_request(
                        "POST", f"/api/jobs/{job_id}/run"
                    ),
                    jobs,
                ))
            self.assertTrue(all(status == 202 for status, _ in starts), starts)
            results = [self.start_and_wait_result_only(job_id) for job_id in jobs]

        self.assertTrue(all(status == 200 for status, _ in results), results)

    def start_and_wait_result_only(self, job_id):
        for _ in range(100):
            status, result = self.client_module.api_request("GET", f"/api/jobs/{job_id}/result")
            if status != 202:
                return status, result
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish in time")

    def test_t07_interrupted_upload_cleans_partial_file_and_keeps_server_alive(self):
        content = b"this upload will be interrupted"
        job_id, _ = self.create_job("text_report", "interrupted.txt", content)
        with socket.create_connection((config.HOST, config.FILE_PORT), timeout=2) as connection:
            send_frame(connection, {
                "action": "UPLOAD",
                "job_id": job_id,
                "filename": "interrupted.txt",
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }, config.MAX_CONTROL_MESSAGE_SIZE)
            connection.sendall(content[:5])

            upload_started = False
            for _ in range(40):
                with self.registry._lock:
                    upload_started = job_id in self.registry._uploads_in_progress
                if upload_started:
                    break
                time.sleep(0.025)
            self.assertTrue(upload_started, "server did not begin receiving the upload")

        for _ in range(40):
            job_dir = config.DATA_DIR / "jobs" / job_id
            with self.registry._lock:
                still_uploading = job_id in self.registry._uploads_in_progress
            if not still_uploading and job_dir.exists() and not list(job_dir.glob(".*.upload.part")):
                break
            time.sleep(0.05)
        status, job = self.client_module.api_request("GET", f"/api/jobs/{job_id}")
        self.assertEqual(status, 200)
        self.assertEqual(job["status"], "WAITING_FOR_UPLOAD")
        self.assertFalse(list(job_dir.glob(".*.upload.part")))
        self.assertEqual(self.client_module.api_request("GET", "/api/operations")[0], 200)


if __name__ == "__main__":
    unittest.main()
