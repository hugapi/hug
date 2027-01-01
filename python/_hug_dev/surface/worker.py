"""Private Linux service transport. Executed from a reviewed app bundle."""

import importlib.util
import json
import os
import signal
import sys
from contextlib import ExitStack
from pathlib import Path

# One request at a time. The input and result sizes exclude arbitrary files,
# application diagnostics and server headers from the wire protocol.
MAX_FRAME = 262144


def start(folder, group, stack):
    from hug._registry import bindings

    from hug import Group, TestClient

    spec = importlib.util.spec_from_file_location("_hug_service", folder / "app.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    routes = vars(module).get(group)
    if not isinstance(routes, Group):
        raise TypeError("Expected the selected Hug group")
    paths = {
        (e.kind.upper(), e.name) for e in bindings(routes) if e.kind in ("get", "post")
    }
    # Use the same in-process router and request lifecycle as hug.asgi.
    return stack.enter_context(TestClient(routes)), paths


def dispatch(client, method, path, values):
    headers = {"accept": "application/json"}
    response = client.request(
        method, path, headers=headers, **({"json": values} if method == "POST" else {})
    )
    code = response.status_code
    if code == 204 or not 200 <= code < 300:
        return [code, None]
    if (
        response.headers.get_content_type() != "application/json"
        or response.headers.get("content-encoding")
        or len(response.content) > (16384 if method == "GET" else 65536)
    ):
        return [502, None]
    return [code, response.json()]


def serve(folder, reader, writer):
    grants = json.loads((folder / "routes.json").read_bytes())
    client = None
    failed = False
    with ExitStack() as stack:
        while raw := reader.readline(MAX_FRAME + 1):
            if len(raw) > MAX_FRAME or not raw.endswith(b"\n"):
                return
            # Bound a wedged callback even if the parent has already exited.
            signal.alarm(20)
            try:
                method, path, values = json.loads(raw)
                if (
                    method not in ("GET", "POST")
                    or not isinstance(path, str)
                    or path not in grants[method]
                    or (method == "POST" and not isinstance(values, dict))
                    or (method == "GET" and values is not None)
                ):
                    result = [403, None]
                elif failed:
                    result = [0, None]
                else:
                    if client is None:
                        # A feed can retry transport loss. It must not automatically
                        # run a partially completed module or lifespan hook again.
                        writer.write(b"starting\n")
                        writer.flush()
                        try:
                            client, paths = start(folder, grants["group"], stack)
                        except BaseException:  # noqa: BLE001 - includes SystemExit at import
                            failed = True
                        else:
                            writer.write(b"ready\n")
                            writer.flush()
                    if failed:
                        result = [0, None]
                    elif (method, path) not in paths:
                        result = [404, None]
                    else:
                        result = dispatch(client, method, path, values)
                reply = json.dumps(
                    result, allow_nan=False, ensure_ascii=False, separators=(",", ":")
                ).encode()
                if len(reply) > MAX_FRAME:
                    reply = b"[502,null]"
            except Exception:  # noqa: BLE001 - suppress application diagnostics on the pipe
                # A write may have happened. The client must never replay it.
                reply = b"[500,null]"
            writer.write(reply + b"\n")
            writer.flush()
            signal.alarm(0)
        signal.alarm(5)


def main():
    # Keep user input, print(), tracebacks and native stdout separate from
    # the protocol, including writes made by dependencies during import.
    with os.fdopen(os.dup(0), "rb") as reader, os.fdopen(os.dup(1), "wb") as writer:
        with open(os.devnull, "r+b") as sink:
            for fd in (0, 1, 2):
                os.dup2(sink.fileno(), fd)
        folder = Path(__file__).resolve().parent
        identifier, version = (folder.parent / ".surface").read_text().splitlines()
        home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        if not home.is_absolute():
            return
        os.umask(0o077)
        state = home / "hug" / "services" / identifier / version
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        if (
            state.is_symlink()
            or state.stat().st_uid != os.getuid()
            or state.stat().st_mode & 0o077
        ):
            return
        os.chdir(state)
        serve(folder, reader, writer)


if __name__ == "__main__":
    main()
