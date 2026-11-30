"""TCP client used by the API process to call the separate RPC worker."""

import socket
import uuid

from common.tcp_framing import recv_frame, send_frame
from server import config


def call_worker(job_id, operation, input_file):
    request_id = uuid.uuid4().hex
    request = {
        "request_id": request_id,
        "job_id": job_id,
        "operation": operation,
        "input_file": input_file,
    }
    with socket.create_connection(
        (config.RPC_HOST, config.RPC_PORT), timeout=config.SOCKET_TIMEOUT
    ) as connection:
        connection.settimeout(config.SOCKET_TIMEOUT)
        send_frame(connection, request, config.MAX_CONTROL_MESSAGE_SIZE)
        response = recv_frame(connection, config.MAX_CONTROL_MESSAGE_SIZE)

    if response.get("request_id") != request_id:
        raise RuntimeError("worker response did not match the RPC request")
    return response
