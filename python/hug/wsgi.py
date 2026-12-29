"""Opt-in bounded, synchronous WSGI compatibility for local applications."""

from http import HTTPStatus
from urllib.parse import quote

from ._client import TestClient, application, check_served_validation
from ._registry import bindings


class Application:
    def __init__(self, app, *, host):
        for entry in bindings(application(app)):
            check_served_validation(entry)
        self.app = app
        self.host = host

    def __call__(self, environ, start_response):
        def refuse(status):
            start_response(f"{status} {HTTPStatus(status).phrase}", [])
            return []

        if (
            environ.get("HTTP_HOST") != self.host
            or environ.get("wsgi.url_scheme") != "http"
        ):
            return refuse(403)
        if environ.get("HTTP_TRANSFER_ENCODING"):
            return refuse(400)
        try:
            size = int(environ.get("CONTENT_LENGTH") or "0")
            if not 0 <= size <= 65536:
                return refuse(413)
            body = environ["wsgi.input"].read(size) if size else b""
            if len(body) != size:
                return refuse(400)
            path = quote(environ["PATH_INFO"].encode("latin1").decode("utf8"))
            if query := environ.get("QUERY_STRING"):
                path += "?" + query
            headers = [
                (key[5:].replace("_", "-"), value)
                for key, value in environ.items()
                if key.startswith("HTTP_") and key != "HTTP_HOST"
            ]
            if environ.get("HTTP_ORIGIN") == "http://" + self.host:
                headers = [
                    (k, "http://127.0.0.1:0" if k == "ORIGIN" else v)
                    for k, v in headers
                ]
            if media := environ.get("CONTENT_TYPE"):
                headers.append(("content-type", media))
            with TestClient(self.app, legacy_http=True) as client:
                response = client.request(
                    environ["REQUEST_METHOD"], path, headers=headers, content=body
                )
        except ValueError:
            return refuse(400)
        status = response.status_code
        start_response(
            f"{status} {HTTPStatus(status).phrase}", list(response.headers.raw_items())
        )
        return [response.content]
