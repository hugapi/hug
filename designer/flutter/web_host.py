"""Private loopback transport for the packaged Flutter shell and one studio pipe."""

import json
import math
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore, Lock

from hug_studio.session import Session, StudioError

_LIMIT = 256 * 1024
_OPS = {"project", "open", "preview", "review", "save", "status", "rescan", "stub"}
_POLICY = (
    "default-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'none'; "
    "script-src 'self' 'wasm-unsafe-eval'; worker-src 'none'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data: blob:; connect-src 'self'; manifest-src 'self'"
)
# Fixed types even on machines with a customized MIME database.
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".wasm": "application/wasm",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".bin": "application/octet-stream",
    ".frag": "application/octet-stream",
    ".txt": "text/plain; charset=utf-8",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
_ROOT_FILES = {
    "index.html",
    "flutter_bootstrap.js",
    "flutter.js",
    "main.dart.js",
    "manifest.json",
    "version.json",
    "favicon.png",
    "favicon.ico",
}


def _asset(web, path):
    # Use literal packaged names. Never decode path separators or follow links.
    if path == "/":
        path = "/index.html"
    if not re.fullmatch(
        r"/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*", path
    ):
        return None
    name = path[1:]
    if name not in _ROOT_FILES and not name.startswith(
        ("assets/", "canvaskit/", "icons/")
    ):
        return None
    file = web / name
    if file.suffix not in _TYPES or (file.suffix == ".html" and name != "index.html"):
        return None
    try:
        if file.resolve(strict=True) == file and file.is_file():
            return file
    except (OSError, RuntimeError):
        pass
    return None


def _object(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return values


def _number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Invalid JSON number")
    return value


class _Handler(BaseHTTPRequestHandler):
    # One bounded request per connection. Do not log paths, headers or bodies.
    timeout = 8

    def log_message(self, *args):
        pass

    def _send(self, code, data, kind):
        self.send_response_only(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", _POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _error(self, code, message):
        body = json.dumps({"ok": False, "error": message}).encode()
        self._send(code, body, "application/json")

    def send_error(self, code, message=None, explain=None):
        # The base implementation echoes arbitrary request text.
        self._error(code, "Invalid studio request.")

    def _local(self):
        origins = self.headers.get_all("Origin", [])
        if (
            self.request_version not in ("HTTP/1.0", "HTTP/1.1")
            or self.path != self.requestline.split()[1]
            or self.headers.defects
            or self.headers.get_all("Host") != [self.server.host]
        ):
            return False
        if self.command == "GET" and self.path != "/api":
            return not origins or origins == [self.server.origin]
        tokens = self.headers.get_all("X-GuiBuilder", [])
        return (
            origins == [self.server.origin]
            and len(tokens) == 1
            and tokens[0].isascii()
            and secrets.compare_digest(tokens[0], self.server.token)
        )

    def do_GET(self):
        if not self._local():
            return self._error(403, "Use the private studio address.")
        file = _asset(self.server.web, self.path)
        if file is None:
            return self._error(404, "Unknown studio asset.")
        try:
            data = file.read_bytes()
        except OSError:
            return self._error(404, "Studio asset unavailable.")
        self._send(200, data, _TYPES[file.suffix])

    def do_POST(self):
        if not self._local():
            return self._error(403, "Use the private studio address.")
        if self.path != "/api":
            return self._error(404, "Unknown studio endpoint.")
        media = self.headers.get_all("Content-Type", [])
        if len(media) != 1 or not re.fullmatch(
            r'application/json(?:[ \t]*;[ \t]*charset=(?:utf-8|"utf-8"))?',
            media[0],
            re.IGNORECASE,
        ):
            return self._error(415, "Send UTF-8 JSON.")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or "Content-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch("[0-9]{1,10}", lengths[0])
        ):
            return self._error(400, "Send one uncompressed JSON request.")
        size = int(lengths[0])
        if size > _LIMIT:
            return self._error(413, "Reduce the request to 256 KiB.")
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError
            request = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_object,
                parse_constant=_number,
                parse_float=_number,
            )
            if not isinstance(request, dict) or "self" in request:
                raise ValueError
            op = request.pop("op", None)
        except (ValueError, RecursionError):
            return self._error(400, "Invalid studio request.")
        if not isinstance(op, str) or op not in getattr(
            self.server.session, "operations", _OPS
        ):
            return self._error(403, "This operation is unavailable in this editor.")
        try:
            # Include the caller's form eligibility checks in the pipe's order.
            with self.server.lock:
                result = self.server.session.request(op, **request)
            data = json.dumps({"ok": True, "result": result}, allow_nan=False).encode()
        except StudioError as exc:
            return self._error(409, str(exc))
        except Exception:  # noqa: BLE001 - never send a traceback over HTTP
            return self._error(500, "Check the project before retrying this request.")
        self._send(200, data, "application/json")


class _Server(ThreadingHTTPServer):
    def __init__(self, web, session):
        if not web.is_absolute() or web.is_symlink() or not _asset(web.resolve(), "/"):
            raise StudioError("The packaged studio web app is missing.")
        self.web = web.resolve()
        self.session = session
        self.token = secrets.token_hex(32)
        self.lock = Lock()
        self.slots = BoundedSemaphore(16)
        super().__init__(("127.0.0.1", 0), _Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    def verify_request(self, request, client_address):
        return self.slots.acquire(blocking=False)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        # A dropped connection never calls for replaying a possible write.
        pass


def serve(web: Path, session: Session, no_open: bool):
    """Block until interrupted. The caller owns the session and trusted build path."""
    with _Server(web, session) as server:
        print(f"{server.origin}/#{server.token}", flush=True)
        if not no_open:
            print("Open the private link above in a local browser.", file=sys.stderr)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
