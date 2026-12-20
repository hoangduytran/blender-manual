"""The private watch-session control protocol: its operations, framing and client (CP8 C5e-2).

One JSON request line and one JSON reply line over a Unix socket that the
LiveHTML server listens on (``livehtml.serving.serving_control``). The watcher
and the MIHR renderer are its clients. Both ends take the protocol from here,
so the renderer (``translations``) does not import the server (``livehtml``).
"""

from __future__ import annotations

from enum import StrEnum
import json
import socket

from common.constants import COMPACT_JSON_SEPARATORS

BYTES_PER_MIB = 1024 * 1024
PROTOCOL_LIMIT = 2 * BYTES_PER_MIB
# Seconds one control request may block on the private serving socket.
CONTROL_TIMEOUT_SECONDS = 45
PROTOCOL_LINE_END = b"\n"


class ServingOperation(StrEnum):
    """Operations of the private watch-session control socket."""

    READY = "ready"
    PREPARE = "prepare"
    COMMIT = "commit"
    SETTLE = "settle"
    NATIVE_BEGIN = "native_begin"
    NATIVE_COMMIT = "native_commit"
    RESOURCE_VERSIONS = "resource_versions"
    RESOURCE_COMMIT = "resource_commit"


class ControlField(StrEnum):
    """JSON keys of control requests and replies."""

    OPERATION = "operation"
    RESULT = "result"
    ERROR = "error"
    DIGESTS = "digests"


def serving_call(endpoint, operation, **fields):
    """Send a bounded control request over the private watch-session socket."""
    request = json.dumps({ControlField.OPERATION: operation, **fields},
                         separators=COMPACT_JSON_SEPARATORS).encode() + PROTOCOL_LINE_END
    if len(request) > PROTOCOL_LIMIT:
        raise ValueError("Serving generation request is too large")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(CONTROL_TIMEOUT_SECONDS)
        connection.connect(endpoint)
        connection.sendall(request)
        with connection.makefile("rb") as stream:
            reply = json.loads(stream.readline(PROTOCOL_LIMIT + 1))
    if ControlField.ERROR in reply:
        raise RuntimeError(reply[ControlField.ERROR])
    return reply.get(ControlField.RESULT)
