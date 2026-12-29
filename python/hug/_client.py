"""In-process tests of trusted applications on the native HTTP router."""

import json as _json
from contextlib import ExitStack
from dataclasses import dataclass
from email.message import Message
from urllib.parse import urlencode

_MISSING = object()


@dataclass(frozen=True)
class TestResponse:
    status_code: int
    headers: Message
    content: bytes

    @property
    def text(self):
        return self.content.decode(self.headers.get_content_charset() or "utf-8")

    def json(self):
        return _json.loads(self.content)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise ValueError(f"HTTP {self.status_code}")


def _routes(app, bridge):
    from . import _worker
    from ._registry import bindings
    from ._signatures import signature

    plans = []
    for entry in bindings(app):
        if entry.kind == "cli":
            continue
        fn = entry.function
        plan = _worker._handler(fn, signature(fn), "dev", entry, bridge)
        plans.append((entry, plan))
    return _worker._http_routes(app, plans, bridge)


def _query(params):
    pairs = params.items() if hasattr(params, "items") else params
    for key, value in pairs:
        for item in value if isinstance(value, (list, tuple)) else (value,):
            if item is not None:
                yield key, str(item).lower() if type(item) is bool else item


class TestClient:
    """Use as a context manager to start and close application resources."""

    __test__ = False

    def __init__(self, app, *, overrides=None, headers=None):
        self.app = app
        self.overrides = dict(overrides or {})
        self.headers = dict(headers or {})
        self._stack = None
        self._router = None

    def __enter__(self):
        from . import _native
        from ._async import AsyncBridge
        from ._lifespan import registered, resources

        if self._stack is not None:
            raise RuntimeError("Client already started.")
        with ExitStack() as stack:
            bridge = stack.enter_context(AsyncBridge())
            bridge.provider_overrides = self.overrides.copy()
            routes = _routes(self.app, bridge)
            router = _native.fixture_routes(routes)
            stack.enter_context(resources(registered(self.app), bridge))
            self._router = router
            self._stack = stack.pop_all()
        return self

    def __exit__(self, *exc):
        stack, self._stack = self._stack, None
        self._router = None
        if stack:
            stack.__exit__(*exc)

    def close(self):
        self.__exit__(None, None, None)

    def request(
        self,
        method,
        path,
        *,
        params=None,
        headers=None,
        cookies=None,
        json=_MISSING,
        content=None,
    ):
        if not path.startswith("/") or path.startswith("//") or "#" in path:
            raise ValueError("Use a local path without a fragment.")
        if params and (query := urlencode(list(_query(params)))):
            path += ("&" if "?" in path else "?") + query
        pairs = list(headers.items() if hasattr(headers, "items") else headers or ())
        keys = {key.lower() for key, _ in pairs}
        pairs.extend((k, v) for k, v in self.headers.items() if k.lower() not in keys)
        if cookies:
            pairs.append(("cookie", "; ".join(f"{k}={v}" for k, v in cookies.items())))
        if json is not _MISSING:
            if content is not None:
                raise ValueError("Supply either json or content.")
            content = _json.dumps(json, allow_nan=False)
            if not any(k.lower() == "content-type" for k, _ in pairs):
                pairs.append(("content-type", "application/json"))
        if isinstance(content, str):
            content = content.encode()
        if self._router is None:
            self.__enter__()
        status, raw, body = self._router.request(
            method.upper(), path, pairs, content or b""
        )
        fields = Message()
        for key, value in raw:
            fields[key] = value
        return TestResponse(status, fields, body)

    def get(self, path, **kwargs):
        return self.request("get", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("post", path, **kwargs)

    def put(self, path, **kwargs):
        return self.request("put", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("patch", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("delete", path, **kwargs)

    def head(self, path, **kwargs):
        return self.request("head", path, **kwargs)

    def options(self, path, **kwargs):
        return self.request("options", path, **kwargs)
