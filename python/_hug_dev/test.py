"""One-shot HTTP requests and command tests."""

from collections.abc import Sequence
from functools import partial
from typing import Literal

from ._client import TestClient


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
    with TestClient(api_or_module, caller_thread=True) as client:
        return client.request(method, url, headers=headers, params=values, **options)


get = partial(call, "GET")
post = partial(call, "POST")
put = partial(call, "PUT")
patch = partial(call, "PATCH")
delete = partial(call, "DELETE")
head = partial(call, "HEAD")
options = partial(call, "OPTIONS")


def invoke(
    command,
    /,
    *args: str,
    input=None,
    env=None,
    cwd=None,
    prog_name=None,
    default_map=None,
    echo_prompts=False,
    color=False,
    exit_message=None,
    usage_errors="print",
    overrides=None,
    capture_fds=False,
    positional_collections=False,
    markup: Literal["rich", "markdown"] | None = None,
    public_choices: str | Sequence[str] | None = None,
):
    """Run a trusted function or group once, passing each CLI word separately.

    Return the same result as CliRunner.invoke. Run serially because the
    runner temporarily changes process streams, environment and directory.
    For tests where every string SystemExit message is public, explicitly
    select exit_message="stdout" or "stderr". The runner quotes terminal
    controls. By default it leaves both streams unchanged.
    """
    from ._commands import CliRunner

    if not all(isinstance(arg, str) for arg in args):
        raise TypeError("Pass each CLI argument as a string. Use *argv for a list.")
    return CliRunner(
        command,
        overrides=overrides,
        capture_fds=capture_fds,
        positional_collections=positional_collections,
        markup=markup,
        public_choices=public_choices,
    ).invoke(
        args,
        input=input,
        env=env,
        cwd=cwd,
        prog_name=prog_name,
        default_map=default_map,
        echo_prompts=echo_prompts,
        color=color,
        exit_message=exit_message,
        usage_errors=usage_errors,
    )


def cli(method, *args, api=None, module=None, collect_output=True, **arguments):
    """Exercise one registered command through CliRunner, without rebinding its policy."""
    import json
    import sys

    from ._commands import CliRunner
    from ._local_calls import raw
    from ._registry import bindings

    if api is not None and module is not None:
        raise ValueError("Select api or module.")
    target = api if api is not None else module
    if isinstance(target, str):
        target = sys.modules[target]
    if isinstance(method, str):
        if target is None:
            raise ValueError("Pass a module or Group for a named command.")
        matches = [
            e
            for e in bindings(target)
            if e.kind == "cli" and method in (e.name, *e.aliases)
        ]
    else:
        fn = raw(method)
        if target is None:
            target = sys.modules[fn.__module__]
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
