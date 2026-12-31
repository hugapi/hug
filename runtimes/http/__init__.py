"""A single explicit JSON operation for a WSGI host."""

from http import HTTPStatus

from hug_core import Busy, InputError, require
from hug_core.binding import KINDS, Binding
from hug_core.wire import LIMIT, decode, encoder, execute

require("@VERSION@")
__all__ = ["Busy", "InputError", "application"]


def application(function, *, authorize, fast=False):
    """Authorize the WSGI environ before exposing a schema or accepting a call."""
    binding = Binding(function)
    encode = encoder(fast)

    def app(environ, start_response):
        def respond(status, data):
            body = encode(data)
            start_response(
                f"{status} {HTTPStatus(status).phrase}",
                [
                    ("Content-Type", "application/json"),
                    ("Content-Length", str(len(body))),
                    ("Cache-Control", "no-store"),
                ],
            )
            return [body]

        try:
            allowed = authorize(environ) is True
        except Exception:  # noqa: BLE001 - never expose private handler details
            allowed = False
        if not allowed:
            return respond(403, {"error": "Access denied."})
        method = environ["REQUEST_METHOD"]
        path = environ.get("PATH_INFO") or "/"
        if path == "/schema" and method == "GET":
            return respond(
                200,
                {"input": binding.schema, "output": {"type": KINDS[binding.output]}},
            )
        if path != "/":
            return respond(404, {"error": "Unknown route."})
        if method != "POST":
            return respond(405, {"error": "Use POST."})
        if (
            environ.get("CONTENT_TYPE", "").partition(";")[0].strip().lower()
            != "application/json"
        ):
            return respond(415, {"error": "Use application/json."})
        try:
            size = int(environ.get("CONTENT_LENGTH") or "0")
            if not 0 < size <= LIMIT:
                return respond(413, {"error": "Expected 1 to 1048576 bytes."})
            raw = environ["wsgi.input"].read(size)
            if len(raw) != size:
                raise ValueError
            values = decode(raw)
        except (ValueError, RecursionError):
            return respond(400, {"error": "Invalid JSON."})
        status, result = execute(binding, values, lambda: allowed)
        return respond(status, {"result" if status == 200 else "error": result})

    return app
