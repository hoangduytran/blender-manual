"""The control-protocol client in its owner module (CP8 C5e-2): one framed request line, a bounded reply, and a
server error raised to the caller, never returned as a result."""

import json
from pathlib import Path
import socket
import sys
import tempfile
import threading

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from common.serving_control import (  # noqa: E402
    PROTOCOL_LIMIT, PROTOCOL_LINE_END, ControlField, ServingOperation, serving_call,
)


@pytest.fixture()
def server():
    """A one-request Unix-socket server replying with the JSON object given to ``answer``; records the request."""
    with tempfile.TemporaryDirectory(prefix='sc-') as folder:   # short: AF_UNIX paths are bounded
        endpoint = str(Path(folder) / 'control')
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(endpoint)
        listener.listen(1)
        seen = []

        def answer(reply):
            def serve():
                connection, _ = listener.accept()
                with connection, connection.makefile('rb') as stream:
                    seen.append(stream.readline(PROTOCOL_LIMIT + 1))
                    connection.sendall(json.dumps(reply).encode() + PROTOCOL_LINE_END)
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            return thread

        try:
            yield endpoint, answer, seen
        finally:
            listener.close()


def test_a_request_is_one_framed_line_and_the_result_is_returned(server):
    endpoint, answer, seen = server
    thread = answer({ControlField.RESULT: 'rev-7'})
    assert serving_call(endpoint, ServingOperation.SETTLE, language='vi', key=[1, 2, 3]) == 'rev-7'
    thread.join(5)
    assert seen[0].endswith(PROTOCOL_LINE_END) and seen[0].count(PROTOCOL_LINE_END) == 1
    assert json.loads(seen[0]) == {'operation': 'settle', 'language': 'vi', 'key': [1, 2, 3]}


def test_a_server_error_is_raised_not_returned(server):
    endpoint, answer, _ = server
    thread = answer({ControlField.ERROR: 'Serving generation was superseded'})
    with pytest.raises(RuntimeError, match='Serving generation was superseded'):
        serving_call(endpoint, ServingOperation.COMMIT, language='vi')
    thread.join(5)


def test_an_oversized_request_is_refused_before_connecting(tmp_path):
    with pytest.raises(ValueError, match='too large'):
        serving_call(str(tmp_path / 'absent'), ServingOperation.COMMIT, files={'x': 'y' * PROTOCOL_LIMIT})
