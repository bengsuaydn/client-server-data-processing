"""Central configuration for the API server and RPC worker."""

from pathlib import Path


# Default bind address. The API server can override this with --host at startup.
HOST = "127.0.0.1"

# REST and file transfer run in the same API server process, on separate ports.
API_PORT = 5000
FILE_PORT = 5001
WEBSOCKET_PORT = 5003
WEBSOCKET_ORIGINS = (
    f"http://localhost:{API_PORT}",
    f"http://127.0.0.1:{API_PORT}",
)

# The RPC worker is a separate process with its own listening port.
RPC_HOST = HOST
RPC_PORT = 5002
SERVER_HOST = "127.0.0.1"

# Store runtime files outside the source-code package by default.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MiB
MAX_CONTROL_MESSAGE_SIZE = 64 * 1024  # 64 KiB
SOCKET_TIMEOUT = 10.0
