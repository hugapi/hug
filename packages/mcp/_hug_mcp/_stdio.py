"""One line of JSON for each message, over standard input and output."""

import json
import os
import sys
from contextlib import contextmanager, redirect_stdout

LIMIT = 16 * 1024 * 1024


@contextmanager
def _streams():
    """Keep both streams for messages. What the application prints goes to stderr.

    This holds for programs that it starts as well.
    """
    original = sys.stdout
    original.flush()
    with (
        os.fdopen(os.dup(0), "rb") as source,
        os.fdopen(os.dup(1), "wb") as sink,
        open(os.devnull, "rb") as empty,
    ):
        try:
            os.dup2(empty.fileno(), 0)
            os.dup2(2, 1)
            with redirect_stdout(sys.stderr):
                yield source, sink
        finally:
            original.flush()
            os.dup2(source.fileno(), 0)
            os.dup2(sink.fileno(), 1)


def _constant(name):
    raise ValueError(name)


def _object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return value


def serve(app):
    from threading import Lock

    from ._server import Session

    turn = Lock()

    def send(message):
        text = json.dumps(message, allow_nan=False).encode() + b"\n"
        with turn:  # A thread of the application may say how far it is.
            sink.write(text)
            sink.flush()

    with _streams() as (source, sink):
        session = Session(app, send)
        while line := source.readline(LIMIT + 1):
            if len(line) > LIMIT:
                return  # Nobody can tell where the next message starts.
            if not line.strip():
                continue
            try:
                text = line.decode("utf-8")
                message = json.loads(
                    text, parse_constant=_constant, object_pairs_hook=_object
                )
            except (ValueError, RecursionError):
                reply = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
            else:
                reply = session.answer(message)
            if reply is not None:
                send(reply)
