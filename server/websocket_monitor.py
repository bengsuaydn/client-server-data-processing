"""Read-only WebSocket updates for connected job-monitor dashboards."""

import json
import logging
import threading

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve


class WebSocketMonitor:
    def __init__(self, registry, host, port, origins):
        self.registry = registry
        self.host = host
        self.port = port
        self.origins = list(origins)
        self._connections = set()
        self._connections_lock = threading.Lock()
        self._server = None
        self._thread = None

    @staticmethod
    def _public_job(job):
        return {
            "job_id": job["job_id"],
            "operation": job["operation"],
            "filename": job["filename"],
            "status": job["status"],
            "result": job.get("result"),
            "error": job.get("error"),
        }

    def _handle_connection(self, connection):
        try:
            with self._connections_lock:
                self._connections.add(connection)
                snapshot = {
                    "type": "snapshot",
                    "jobs": [self._public_job(job) for job in self.registry.list_jobs()],
                }
                connection.send(json.dumps(snapshot, ensure_ascii=False))

            # A monitor can observe updates only. Any client data is rejected.
            while True:
                connection.recv()
                connection.close(code=1008, reason="monitor is read-only")
                return
        except ConnectionClosed:
            pass
        except OSError:
            logging.info("event=websocket_client_disconnected")
        finally:
            with self._connections_lock:
                self._connections.discard(connection)

    def publish(self, event_type, job):
        message = json.dumps({
            "type": event_type,
            "job": self._public_job(job),
        }, ensure_ascii=False)
        disconnected = []
        with self._connections_lock:
            for connection in self._connections:
                try:
                    connection.send(message)
                except (ConnectionClosed, OSError):
                    disconnected.append(connection)
            for connection in disconnected:
                self._connections.discard(connection)

    def start(self):
        self._server = serve(
            self._handle_connection,
            self.host,
            self.port,
            origins=self.origins,
            max_size=64 * 1024,
            ping_interval=20,
            ping_timeout=20,
            compression=None,
        )
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="websocket-monitor",
            daemon=True,
        )
        self._thread.start()

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
        if self._thread is not None:
            self._thread.join(timeout=5)
