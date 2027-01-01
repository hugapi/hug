"""Call the routes of a group in a test, without a server or a socket."""

import json as _json
import re
from email.message import Message
from typing import Any, Self
from urllib.parse import urlencode

import hug

from ._app import App, local

_MISSING = object()


class TestResponse:
    """What came back. data is the body, read by its media type."""

    __test__ = False

    def __init__(self, status_code: int, headers: Message, content: bytes) -> None:
        self.status_code, self.headers, self.content = status_code, headers, content

    @property
    def data(self) -> Any:
        media = self.headers.get("content-type", "").partition(";")[0]
        if self.content and media == "application/json":
            return self.json()
        return self.text if media.startswith("text/") else self.content

    @property
    def text(self) -> str:
        return self.content.decode()

    def json(self) -> Any:
        return _json.loads(self.content)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise ValueError(f"HTTP {self.status_code}")


class TestClient:
    """Use as a context manager: with hug.TestClient(group) as client."""

    __test__ = False

    def __init__(self, app: "hug.Group", *, headers: Any = None) -> None:
        if not isinstance(app, hug.Group):
            raise TypeError("Use a hug.Group. Modules with @hug.get need hug-dev.")
        self.app, self.headers = app, dict(headers or {})
        self._ready: App | None = None

    def __enter__(self) -> Self:
        if self._ready is not None:
            raise RuntimeError("Client already started.")
        self._ready = App(self.app)
        return self

    def __exit__(self, *exc: object) -> None:
        self._ready = None

    def close(self) -> None:
        self._ready = None

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Any = None,
        headers: Any = None,
        cookies: Any = None,
        json: Any = _MISSING,
        data: Any = None,
        files: None = None,
        content: bytes | str | None = None,
    ) -> TestResponse:
        if self._ready is None:
            raise RuntimeError("Use the client in a with statement.")
        if files is not None:
            raise ImportError("files= needs hug-dev.", name="_hug_dev")
        if not local(path):
            raise ValueError("Use a local path without a fragment.")
        pairs = [*(headers.items() if hasattr(headers, "items") else headers or ())]
        names = {name.lower() for name, _ in pairs}
        if sum((data is not None, content is not None, json is not _MISSING)) > 1:
            raise ValueError("Choose data, json or content.")
        if params:
            query = urlencode(list(_query(params)))
            path += ("&" if "?" in path else "?") + query if query else ""
        if cookies:
            pairs.append(("Cookie", "; ".join(f"{k}={v}" for k, v in cookies.items())))
        media = None
        if data is not None:
            if "content-type" in names:
                raise ValueError("Use content= for a custom Content-Type.")
            content = urlencode(list(_query(data)))
            media = "application/x-www-form-urlencoded"
        elif json is not _MISSING:
            content, media = _json.dumps(json), "application/json"
        if media and "content-type" not in names:
            pairs.append(("Content-Type", media))
            names.add("content-type")
        pairs += [(k, v) for k, v in self.headers.items() if k.lower() not in names]
        if not all(re.fullmatch(r"[!-~]+", part) for part in (method, path)) or any(
            not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
            or not re.fullmatch(r"[\t -~]*", str(value))
            for name, value in pairs
        ):
            raise ValueError("Encode the path and use plain header names and values.")
        body = content.encode() if isinstance(content, str) else content or b""
        status, fields, answer = self._ready.answer(method, path, pairs, body)
        found = Message()
        for name, value in fields:
            found[name] = value
        return TestResponse(status, found, answer)

    def get(self, path: str, **given: Any) -> TestResponse:
        return self.request("get", path, **given)

    def post(self, path: str, **given: Any) -> TestResponse:
        return self.request("post", path, **given)

    def put(self, path: str, **given: Any) -> TestResponse:
        return self.request("put", path, **given)

    def patch(self, path: str, **given: Any) -> TestResponse:
        return self.request("patch", path, **given)

    def delete(self, path: str, **given: Any) -> TestResponse:
        return self.request("delete", path, **given)

    def head(self, path: str, **given: Any) -> TestResponse:
        return self.request("head", path, **given)

    def options(self, path: str, **given: Any) -> TestResponse:
        return self.request("options", path, **given)


def _query(given):
    """Pairs, with one for each item of a list."""
    for name, value in given.items() if hasattr(given, "items") else given:
        for item in value if isinstance(value, (list, tuple)) else (value,):
            yield name, str(item).lower() if type(item) is bool else item
