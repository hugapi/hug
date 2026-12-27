"""A disposable link to a single inert HTML preview produced by Rust.

Each preview has its own loopback origin, no studio session or application
routes, and a short-lived, single-use URL. Never accept HTML from a client.
"""

import secrets
import time
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer
from threading import Event, Thread

from hug_studio.session import StudioError

_POLICY = (
    "sandbox; default-src 'none'; style-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class _Preview(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *_):
        pass

    def send_error(self, code, *_):
        self.send_response_only(code)
        self.send_header("Connection", "close")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        server = self.server
        if (
            self.headers.get_all("Host") != [server.host]
            or self.headers.defects
            or self.path != self.requestline.split()[1]
            or not self.path.isascii()
            or not secrets.compare_digest(self.path, server.path)
            or server.closed.is_set()
            or time.monotonic() >= server.expires
        ):
            return self.send_error(404)
        server.closed.set()
        self.send_response_only(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(server.document)))
        self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", _POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(server.document)


class Preview(TCPServer):
    timeout = 0.25

    def __init__(self, html):
        if not isinstance(html, str) or not html.startswith("<!doctype html>"):
            raise StudioError("No verified HTML preview is available.")
        self.document = html.encode()
        self.closed = Event()
        self.expires = time.monotonic() + 90
        self.path = "/" + secrets.token_hex(24)
        try:
            super().__init__(("127.0.0.1", 0), _Preview)
            self.host = f"127.0.0.1:{self.server_address[1]}"
            self.url = f"http://{self.host}{self.path}"
            Thread(target=self._serve, daemon=True).start()
        except (OSError, RuntimeError) as exc:
            if hasattr(self, "socket"):
                self.server_close()
            raise StudioError("Cannot start a private HTML preview.") from exc

    def handle_error(self, *_):
        # A disconnected browser must not log its request or URL.
        pass

    def _serve(self):
        with self:
            while not self.closed.is_set() and time.monotonic() < self.expires:
                self.handle_request()
        self.document = b""
