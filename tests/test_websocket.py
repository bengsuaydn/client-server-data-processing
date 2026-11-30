"""Bonus checks for the read-only live job monitor."""

import json
import socket
import unittest
from pathlib import Path

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from server.job_registry import JobRegistry
from server.websocket_monitor import WebSocketMonitor


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WebSocketMonitorTests(unittest.TestCase):
    def test_t08_snapshot_live_updates_read_only_and_panel_counts(self):
        port = free_port()
        origin = "http://127.0.0.1:5000"
        registry = JobRegistry()
        monitor = WebSocketMonitor(registry, "127.0.0.1", port, [origin])
        registry.set_on_change(monitor.publish)
        monitor.start()
        uri = f"ws://127.0.0.1:{port}"

        try:
            with connect(uri, origin=origin, open_timeout=3) as first:
                with connect(uri, origin=origin, open_timeout=3) as second:
                    first_snapshot = json.loads(first.recv(timeout=3))
                    second_snapshot = json.loads(second.recv(timeout=3))
                    self.assertEqual(first_snapshot, {"type": "snapshot", "jobs": []})
                    self.assertEqual(second_snapshot, {"type": "snapshot", "jobs": []})

                    job = registry.create_job("text_report", "live.txt")
                    first_event = json.loads(first.recv(timeout=3))
                    second_event = json.loads(second.recv(timeout=3))
                    self.assertEqual(first_event["job"]["job_id"], job["job_id"])
                    self.assertEqual(second_event["job"]["status"], "WAITING_FOR_UPLOAD")

                    first.send("client messages are not allowed")
                    with self.assertRaises(ConnectionClosed):
                        first.recv(timeout=3)

                    registry.finish_upload(job["job_id"])
                    self.assertEqual(json.loads(second.recv(timeout=3))["job"]["status"], "READY")
                    result = {"character_count": 4, "word_count": 1, "line_count": 1}
                    self.assertTrue(registry.start_job(job["job_id"]))
                    self.assertEqual(json.loads(second.recv(timeout=3))["job"]["status"], "PROCESSING")
                    self.assertTrue(registry.complete_job(
                        job["job_id"], result, "text_report.json"
                    ))
                    completed_event = json.loads(second.recv(timeout=3))
                    self.assertEqual(completed_event["job"]["result"], result)

            page = (Path(__file__).resolve().parent.parent / "web" / "monitor.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('id="active-count"', page)
            self.assertIn('id="completed-count"', page)
            self.assertIn('id="failed-count"', page)
            self.assertIn("<th>Result</th>", page)
        finally:
            monitor.stop()


if __name__ == "__main__":
    unittest.main()
