"""Legacy HTTP test spelling, backed by the real in-process router."""

from collections.abc import Mapping, MutableMapping
from contextlib import nullcontext
from functools import partial
from http import HTTPStatus
from types import SimpleNamespace

from ._client import TestClient


class _Headers(MutableMapping):
    """A standalone, case-insensitive snapshot for the legacy test API."""

    def __init__(self, headers):
        self._fields = {}
        self.update(headers)

    def __getitem__(self, key):
        if not isinstance(key, str):
            raise KeyError(key)
        return self._fields[key.lower()][1]

    def __setitem__(self, key, value):
        if not isinstance(key, str):
            raise TypeError("Use a string header name.")
        self._fields[key.lower()] = (key, value)

    def __delitem__(self, key):
        if not isinstance(key, str):
            raise KeyError(key)
        del self._fields[key.lower()]

    def __iter__(self):
        return (key for key, _ in self._fields.values())

    def __len__(self):
        return len(self._fields)

    def __eq__(self, other):
        if not isinstance(other, Mapping):
            return NotImplemented
        if not all(isinstance(key, str) for key in other):
            return False
        return {k: pair[1] for k, pair in self._fields.items()} == {
            k.lower(): v for k, v in other.items()
        }

    def __repr__(self):
        return repr(dict(self.items()))

    def copy(self):
        return _Headers(self.items())


class Client:
    """Reuse a router and application lifespan inside a with block."""

    def __init__(self, api_or_module):
        self.app = TestClient(api_or_module, legacy_http=True)
        self.app._caller_thread = True
        self._active = False

    def __enter__(self):
        self.app.__enter__()
        self._active = True
        return self

    def __exit__(self, *exc):
        self._active = False
        return self.app.__exit__(*exc)

    def __getattr__(self, name):
        if name in ("get", "post", "put", "delete", "patch", "head", "options"):
            return partial(call, name.upper(), self)
        raise AttributeError(name)


def call(
    method,
    api_or_module,
    url,
    body=None,
    headers=None,
    params=None,
    query_string="",
    scheme="http",
    host=None,
    **kwargs,
):
    if scheme != "http" or host not in (None, "127.0.0.1:0"):
        raise ValueError("Use hug.asgi.Application to test other hosts or schemes.")
    if not url.startswith("/"):
        url = "/" + url
    if query_string:
        url += ("&" if "?" in url else "?") + query_string.removeprefix("?")
    values = {**(params or {}), **kwargs}
    options = {}
    if method.upper() == "GET" and isinstance(body, dict):
        if values.keys() & body.keys():
            raise ValueError("Duplicate GET input.")
        values.update(body)
    elif body is not None:
        options["content" if isinstance(body, (bytes, str)) else "json"] = body
    target = (
        api_or_module if isinstance(api_or_module, Client) else Client(api_or_module)
    )
    with nullcontext(target.app) if target._active else target.app as client:
        response = client.request(
            method, url, headers=headers, params=values, **options
        )
    media = response.headers.get("content-type", "")
    data = response.content
    if data and "application/json" in media:
        data = response.json()
    elif media.startswith("text/"):
        data = response.text
    code = response.status_code
    phrase = HTTPStatus(code).phrase if code in HTTPStatus._value2member_map_ else ""
    return SimpleNamespace(
        status=f"{code} {phrase}".strip(),
        status_code=code,
        data=data,
        headers_dict=_Headers((k.lower(), v) for k, v in response.headers.items()),
        headers=list(response.headers.items()),
        content_type=media,
    )


get = partial(call, "GET")
post = partial(call, "POST")
put = partial(call, "PUT")
patch = partial(call, "PATCH")
delete = partial(call, "DELETE")
head = partial(call, "HEAD")
options = partial(call, "OPTIONS")


def cli(method, *args, api=None, module=None, collect_output=True, **arguments):
    """Exercise one registered command through CliRunner, without rebinding its policy."""
    import json
    import sys

    from ._commands import CliRunner
    from ._compat import API
    from ._local import raw
    from ._registry import bindings

    if api is not None and module is not None:
        raise ValueError("Select api or module.")
    target = api if api is not None else module
    if isinstance(target, API):
        target = target.group
    if isinstance(target, str):
        target = sys.modules[target]
    if isinstance(method, str):
        if target is None:
            raise ValueError("Pass a module or API for a named command.")
        matches = [
            e
            for e in bindings(target)
            if e.kind == "cli" and method in (e.name, *e.aliases)
        ]
    else:
        fn = raw(method)
        if target is None:
            target = (
                getattr(fn, "__hug_object_group__", None) or sys.modules[fn.__module__]
            )
        matches = [
            e
            for e in bindings(target)
            if e.kind == "cli"
            and getattr(e.function, "__func__", e.function)
            is getattr(fn, "__func__", fn)
        ]
    if len(matches) != 1:
        raise ValueError(
            "Select one registered command. Use CliRunner for groups and aliases."
        )
    argv = [*matches[0].name.split(), *map(str, args)]
    for key, values in arguments.items():
        name = key.replace("_", "-")
        for value in values if isinstance(values, (tuple, list)) else (values,):
            if type(value) is bool:
                argv.append("--" + ("" if value else "no-") + name)
            else:
                argv.append("--" + name + "=" + str(value))
    result = CliRunner(target).invoke(argv)
    if result.exit_code:
        return result.exception or ValueError(result.stderr)
    if not collect_output:
        print(result.stdout, end="")
        return None
    try:
        return json.loads(result.stdout)
    except ValueError:
        return result.stdout.removesuffix("\n")


head = partial(call, "HEAD")
options = partial(call, "OPTIONS")
