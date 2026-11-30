"""Low-level helpers shared by TCP protocol endpoints."""

import json


FRAME_HEADER_SIZE = 4 # It says that each message will begin with 4 bytes indicating its length


def recv_exact(sock, byte_count):
    # sock: The socket connection from which we will receive data.
    #
    #
    #
    # byte_count: How many bytes of data we want to retrieve.
    # It receives the required amount of bytes.
    if byte_count < 0:
        raise ValueError("byte_count cannot be negative")

    received = bytearray()
    while len(received) < byte_count:
        # The client creates a socket and passes it to the function.
        chunk = sock.recv(byte_count - len(received))
        if not chunk:
            raise ConnectionError("socket closed before all requested bytes arrived")
        received.extend(chunk)

    return bytes(received)


def recv_frame(sock, max_message_size):
    """Read one length-prefixed UTF-8 JSON message from a socket."""
    header = recv_exact(sock, FRAME_HEADER_SIZE)
    body_length = int.from_bytes(header, byteorder="big")

    if body_length > max_message_size:
        raise ValueError("control message exceeds the allowed size")

    body = recv_exact(sock, body_length)
    message_text = body.decode("utf-8")
    message = json.loads(message_text)
    if not isinstance(message, dict):
        raise ValueError("control message must be a JSON object")
    return message


def send_frame(sock, message, max_message_size):
    """Encode and send one length-prefixed UTF-8 JSON message."""
    message_text = json.dumps(message, allow_nan=False)
    body = message_text.encode("utf-8")

    if len(body) > max_message_size:
        raise ValueError("control message exceeds the allowed size")

    header = len(body).to_bytes(FRAME_HEADER_SIZE, byteorder="big")
    sock.sendall(header + body)
