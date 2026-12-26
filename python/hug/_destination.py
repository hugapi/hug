"""Local renderers bound to one selected destination. No client-side app imports."""

import argparse
import json
import os
import re
import secrets
import socket
import stat
import sys
from pathlib import Path
from typing import Any

from . import _native
from ._errors import InputError
from ._execution import (
    LIMIT,
    UNKNOWN,
    _dispatch,
    _inspect,
    _name,
    _plain,
    _validate,
    describe,
    encode,
    source,
)
from ._projection import compile_result


def _socket_path(path):
    parent = path.parent.stat()
    if not hasattr(socket, "AF_UNIX") or not hasattr(os, "getuid"):
        raise ValueError("Local destinations need Unix sockets.")
    if (
        parent.st_uid != os.getuid()
        or parent.st_mode & 0o077
        or path.parent.is_symlink()
    ):
        raise ValueError("Use a private socket directory you own (chmod 700).")
    if len(os.fsencode(path)) >= 104:
        raise ValueError("Use a shorter socket path.")
    return str(path)


def _read(conn):
    data = bytearray()
    while block := conn.recv(min(LIMIT + 1 - len(data), 8192)):
        data.extend(block)
        if len(data) > LIMIT:
            raise ValueError("Message too large.")

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Repeated message key.")
        return obj

    return json.loads(data.decode(), object_pairs_hook=unique)


def serve(name, path):
    filename = source(name)
    contract = describe(filename, name)
    address = _socket_path(path)
    generation = secrets.token_hex(16)
    loaded = {}
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(address)
        inode = path.lstat().st_ino
        try:
            path.chmod(0o600)
            server.listen(16)
            print(f"Serving {name} on {path} (local user only)", flush=True)
            while True:
                conn, _ = server.accept()
                with conn:
                    conn.settimeout(5)
                    try:
                        event = _read(conn)
                        reply = _dispatch(filename, contract, event, generation, loaded)
                        conn.sendall(encode(reply))
                    except (OSError, ValueError, RecursionError):
                        continue
        finally:
            if path.exists() and path.lstat().st_ino == inode:
                path.unlink()


def local(path, event, endpoint):
    data = encode(event)
    address = _socket_path(path)
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(30)
        try:
            info = path.lstat()
            if (
                not stat.S_ISSOCK(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
            ):
                raise ValueError("Check the destination socket owner and permissions.")
            if not os.path.samestat(info, endpoint):
                raise ValueError("Destination changed. Reopen before submitting.")
            conn.connect(address)
            if not os.path.samestat(path.lstat(), endpoint):
                raise ValueError("Destination changed. Nothing was sent.")
        except OSError:
            raise ValueError(
                "Destination unavailable. Start hug serve NAME --socket PATH. Nothing was sent."
            ) from None
        try:
            conn.sendall(data)
            conn.shutdown(socket.SHUT_WR)
            return _read(conn)
        except (OSError, ValueError, RecursionError):
            raise ValueError(UNKNOWN) from None


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"Pass {option_string} only once.")
        setattr(namespace, self.dest, values)


def options(parser):
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--on", type=Path, action=_Once, metavar="SOCKET")
    group.add_argument("--aws", action="store_true")
    for flag in ("account", "profile", "region", "function"):
        parser.add_argument("--" + flag, action=_Once)
    parser.add_argument(
        "--remote-only",
        action="store_true",
        help="Use the destination contract without local source.",
    )


def connect(args, name):
    _name(name)
    if args.aws:
        from ._aws import Destination, pinned

        dest = Destination(
            args.account,
            args.profile,
            args.region,
            args.function if args.function is not None else "hug-" + name,
        )
        location = dest.arn + ":live"

        send = pinned(dest)
    else:
        if any(
            x is not None
            for x in (args.account, args.profile, args.region, args.function)
        ):
            raise ValueError("Use AWS options only with --aws.")
        location = str(args.on)
        _socket_path(args.on)
        try:
            endpoint = args.on.lstat()
        except OSError:
            raise ValueError(
                "Destination unavailable. Start hug serve NAME --socket PATH."
            ) from None

        def send(event):
            return local(args.on, event, endpoint)

    path = None if args.remote_only else source(name)
    expected = describe(path, name) if path else None
    reply = send({"action": "describe", "name": name})
    try:
        if set(reply) != {"id", "contract"}:
            raise ValueError
        identity = reply["id"]
        contract = reply["contract"]
        if not re.fullmatch("[0-9a-f]{64}", identity):
            raise ValueError
        fields = _validate(contract, name)
    except (KeyError, TypeError, ValueError, _native.PlanError, RecursionError):
        raise ValueError(
            "Destination refused discovery or returned an incompatible operation."
        ) from None
    if expected and encode(expected) != encode(contract):
        raise ValueError(
            "Source or contract differs. Review hug inspect NAME --remote-only at this destination and update explicitly."
        )
    print(f"Execution {location!a} · {name} · {identity[:12]}", file=sys.stderr)

    project = compile_result(Any)

    def remote(_actor, **values):
        event = {"action": "invoke", "name": name, "id": identity, "values": values}
        try:
            encode(event)
            response = send(event)
            encode(response)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from None
        status = response.get("status") if type(response) is dict else None
        if type(status) is not str:
            raise RuntimeError(UNKNOWN)
        if status == "ok" and "value" in response:
            value = project(response["value"])
            if isinstance(value, str) and not all(
                c.isprintable() or c in "\n\t" for c in value
            ):
                raise RuntimeError("Unsafe result text withheld.")
            return value
        if status in ("invalid", "correction"):
            errors = response.get("errors")
            if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                key = errors[0].get("field")
                message = errors[0].get("message")
                if (
                    key in [f[0] for f in fields]
                    and _plain(message)
                    and message.isprintable()
                ):
                    raise InputError(key, message)
        reason = {
            "refused": "Destination refused this operation. Review its version and reopen.",
            "busy": "Destination busy. This call was declined.",
            "output_failed": "Remote output guarantee failed. Check effects before retrying.",
            "failed": "Remote execution failed. Check effects before retrying.",
        }.get(status, UNKNOWN)
        raise RuntimeError(reason)

    plan = (remote, name, contract["doc"], fields)
    settings = (
        _native.presentation(path, name, [f[0] for f in fields]) if path else "{}"
    )
    return plan, settings, reply


def example(name, case, plan, contract):
    from ._fixtures import _equal

    path = source(name)
    catalog = _inspect(name, Path.cwd(), examples=True).get("examples", {})
    if describe(path, name) != contract:
        raise ValueError("Source changed while reading examples. Review again.")
    matches = [e for e in catalog.get("cases", []) if e.get("name") == case]
    if catalog.get("issues") or len(matches) != 1:
        raise ValueError("Review this public example with hug inspect NAME --examples.")
    item = matches[0]
    expected = item.get("expectation") or {}
    if (
        expected.get("kind") != "returns"
        or not isinstance(item.get("inputs"), dict)
        or not set(item["inputs"]) <= {f[0] for f in plan[3]}
    ):
        raise ValueError(
            "Select a public scalar example with an explicit return value."
        )
    reply = json.loads(_native.invoke_json(plan, encode(item["inputs"]).decode()))
    passed = reply["status"] == "ok" and _equal(reply["value"], expected["value"])
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


def run(argv):
    action, *arguments = argv
    parser = argparse.ArgumentParser(
        prog=f"hug {action}", allow_abbrev=False, add_help=action != "run"
    )
    parser.add_argument("name")
    if action == "serve":
        parser.add_argument("--socket", required=True, type=Path, action=_Once)
        args = parser.parse_args(arguments)
        return serve(_name(args.name), args.socket)
    options(parser)
    if action == "test":
        parser.add_argument("--example", required=True, action=_Once)
    if action == "web":
        parser.add_argument("--no-open", action="store_true")
    if action == "inspect":
        parser.add_argument("--json", action="store_true")
    inputs = []
    if action == "run" and "--" in arguments:
        split = arguments.index("--")
        arguments, inputs = arguments[:split], arguments[split + 1 :]
    args, rest = parser.parse_known_args(arguments)
    rest.extend(inputs)
    if action != "run" and rest:
        parser.error("Unsupported options for destination.")
    if action == "test" and args.remote_only:
        parser.error("Use a named local example and matching source.")
    plan, settings, reply = connect(args, args.name)
    if action == "run":
        fields = {
            "--" + field["name"].replace("_", "-")
            for field in reply["contract"]["fields"]
        }
        controls = {
            "--remote-only",
            "--on",
            "--aws",
            "--profile",
            "--region",
            "--function",
            "--account",
        }
        for token in arguments[arguments.index(args.name) + 1 :]:
            if token.partition("=")[0] in fields & controls:
                parser.error(
                    "Ambiguous option. Put destination options before NAME and function values after --."
                )
    if action == "inspect":
        print(json.dumps(reply, indent=2))
        return 0
    if action == "test":
        return example(args.name, args.example, plan, reply["contract"])
    if action == "ui":
        from . import _desktop

        return _desktop.launch(plan, settings)
    if action == "web":
        return _native.execute(
            "ui", plan, ["--no-open"] if args.no_open else [], False, settings, []
        )
    return _native.execute("run", plan, rest, False, None, [])
