"""Serve a group on a WSGI server, behind the exact host that it is meant for."""

import re
from collections.abc import Callable, Iterable
from http import HTTPStatus
from typing import Any
from urllib.parse import quote, unquote

import hug

from ._app import App, local


class Application:
    """Serve one group. The server decides how many threads and processes run it.

    A request for another host or origin is refused. Behind a proxy, let the
    server set the scheme and the host of the request before it gets here.
    """

    def __init__(
        self, app: "hug.Group", *, host: str, prefix: str = "", scheme: str = "http"
    ) -> None:
        if not isinstance(app, hug.Group):
            raise TypeError("Use a hug.Group. Modules with @hug.get need hug-dev.")
        if prefix and not re.fullmatch(r"(/[a-zA-Z0-9_-]+)+", prefix):
            raise ValueError("Use an absolute mount prefix without a trailing slash.")
        if scheme not in ("http", "https"):
            raise ValueError("Use scheme='http' or 'https'.")
        if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", host):
            raise ValueError("Supply a host name with optional port, without a scheme.")
        self._host, self._prefix, self._scheme = host.lower(), prefix, scheme
        self._ready = App(app, prefix)

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        status, headers, body = self._answer(environ)
        try:
            phrase = HTTPStatus(status).phrase
        except ValueError:
            phrase = "Status"
        start_response(f"{status} {phrase}", headers)
        return [body]

    def _answer(self, environ):
        origin = environ.get("HTTP_ORIGIN", "").lower()
        if (
            environ.get("wsgi.url_scheme") != self._scheme
            or environ.get("HTTP_HOST", "").lower() != self._host
            or origin not in ("", f"{self._scheme}://{self._host}")
        ):
            return _plain(403)
        try:
            # WSGI gives the decoded path as bytes in Latin-1.
            path = environ.get("PATH_INFO", "").encode("latin1").decode("utf-8")
        except UnicodeError:
            return _plain(400)
        prefix, target = self._prefix, quote(path, safe="/")
        if environ.get("SCRIPT_NAME", "") != prefix:
            return _plain(400)
        # Some servers keep the target as it was sent, where %2F is not a slash.
        # It has the prefix still, and must name the same path.
        raw = environ.get("RAW_URI") or environ.get("REQUEST_URI") or ""
        if raw.startswith("/"):
            whole = raw.partition("?")[0]
            try:
                same = unquote(whole, errors="strict") == prefix + path
            except UnicodeDecodeError:
                same = False
            if not same or prefix and not (whole + "/").startswith(prefix + "/"):
                return _plain(400)
            target = whole[len(prefix) :]
        query = environ.get("QUERY_STRING", "")
        target = (target or "/") + ("?" + query if query else "")
        if len(target) > 8192:
            return _plain(414)
        if not local(target) or not re.fullmatch(r"[!-~]+", target):
            return _plain(400)
        method = environ["REQUEST_METHOD"]
        if not re.fullmatch("[A-Z]+", method):
            return _plain(400)
        if environ.get("HTTP_TRANSFER_ENCODING") and not environ.get(
            "wsgi.input_terminated"
        ):
            return _plain(400)
        size = environ.get("CONTENT_LENGTH") or "0"
        if not re.fullmatch("[0-9]{1,18}", size):
            return _plain(400)
        size, limit = int(size), self._ready.limit(method, target)
        if size > limit:
            return _plain(413)
        ended = environ.get("wsgi.input_terminated") and not size
        body = environ["wsgi.input"].read(limit + 1 if ended else size)
        if len(body) != size and not ended:
            return _plain(400)  # The caller left before the end.
        if len(body) > limit:
            return _plain(413)
        headers = [
            (name[5:].replace("_", "-").lower(), value)
            for name, value in environ.items()
            if name.startswith("HTTP_") and name not in ("HTTP_HOST", "HTTP_ORIGIN")
        ]
        if media := environ.get("CONTENT_TYPE"):
            headers.append(("content-type", media))
        if not all(
            re.fullmatch("[!#$%&'*+.^`|~0-9a-z-]+", name)
            and re.fullmatch(r"[\t -~]*", value)
            for name, value in headers
        ):
            return _plain(400)
        return self._ready.answer(method, target, headers, body)


def _plain(status):
    return status, [("content-length", "0")], b""
