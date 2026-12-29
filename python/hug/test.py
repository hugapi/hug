"""Legacy HTTP test spelling, backed by the real in-process router."""

from functools import partial
from types import SimpleNamespace

from ._client import TestClient


def call(method, api_or_module, url, body=None, headers=None, params=None, **kwargs):
    options = {}
    if body is not None:
        options["content" if isinstance(body, (bytes, str)) else "json"] = body
    with TestClient(api_or_module, legacy_http=True) as client:
        response = client.request(
            method, url, headers=headers, params={**(params or {}), **kwargs}, **options
        )
    media = response.headers.get("content-type", "")
    data = response.content
    if data and "application/json" in media:
        data = response.json()
    elif media.startswith("text/"):
        data = response.text
    return SimpleNamespace(
        status=response.status_code,
        data=data,
        headers_dict=dict(response.headers.items()),
        content_type=media,
    )


get = partial(call, "GET")
post = partial(call, "POST")
put = partial(call, "PUT")
patch = partial(call, "PATCH")
delete = partial(call, "DELETE")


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
