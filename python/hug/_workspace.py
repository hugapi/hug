"""Private, local explorer session. Only the child holds live Python values.

This is a resource and lifetime boundary for explicitly trusted code. It is
not a sandbox. Never route public HTTP or MCP calls to this worker.
"""

import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
from pathlib import Path

_MAX_REQUEST = 256 * 1024
_MAX_REPLY = 4 * 1024 * 1024


def _error(message):
    return {"ok": False, "error": message}


def _encode(message):
    return json.dumps(message, allow_nan=False, separators=(",", ":")).encode() + b"\n"


def _save(message, response):
    # Keep the launch folder in the host. Trusted Python calls can change
    # the child's working directory and must not redirect an export.
    filename = message.get("filename")
    if type(filename) is not str or not re.fullmatch(
        r"[A-Za-z][A-Za-z0-9_]{0,99}\.py", filename
    ):
        return _error("Choose a simple Python filename such as workflow.py.")
    if not response.get("ok"):
        return response
    if not response.get("source") or response.get("digest") != message.get("digest"):
        return _error("Preview the current Python before saving.")
    if Path(filename).stem in re.findall(
        r"^(?:from|import) ([a-zA-Z][a-zA-Z0-9_]*)", response["source"], re.MULTILINE
    ):
        return _error("Choose a filename that does not shadow an imported module.")
    try:
        with os.fdopen(
            os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
            "w",
            encoding="utf-8",
            newline="\n",
        ) as output:
            output.write(response["source"])
    except FileExistsError:
        return _error("File already exists. Choose a new filename.")
    except OSError:
        return _error("Could not finish writing the file. Check the launch folder.")
    return {"ok": True, "saved": filename, "objects": response["objects"]}


class Workspace:
    """Start lazily, run at most one operation, and never replay after failure."""

    def __init__(self, timeout=30):
        self.timeout = timeout
        self._busy = threading.Lock()
        self._guard = threading.Lock()
        self._worker = None
        self._completed = ""
        self._interrupted = False

    def _start(self):
        with self._guard:
            if self._worker is None:
                parent, child = socket.socketpair()
                with child:
                    try:
                        process = subprocess.Popen(
                            [
                                sys.executable,
                                "-I",
                                "-m",
                                "hug._workspace",
                                str(child.fileno()),
                            ],
                            pass_fds=(child.fileno(),),
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            env={
                                **os.environ,
                                "OPENBLAS_NUM_THREADS": "1",
                                "OMP_NUM_THREADS": "1",
                            },
                        )
                    except BaseException:
                        parent.close()
                        raise
                self._worker = process, parent
            return self._worker

    def close(self):
        self._end(discard=True)

    def _end(self, *, discard):
        with self._guard:
            if discard:
                self._completed = ""
            self._interrupted = bool(self._completed)
            if self._worker:
                process, connection = self._worker
                self._worker = None
                connection.close()
                process.kill()
                process.wait()

    def _recover(self, message):
        # Never restart Python or repeat an interrupted operation to export.
        op = message.get("op")
        if op == "list":
            return {"ok": True, "objects": []}
        if op not in ("source", "save"):
            return _error(
                "Export completed Python if needed. Reset or run a new call to start again."
            )
        if message.get("prefix") is not True:
            return dict(
                _error("Only completed Python is available."),
                recoverable=True,
                interrupted=True,
            )
        source = (
            "# Worker interrupted. The last action may have had effects.\n"
            "# Check imports and versions again before running these earlier steps.\n"
            + self._completed
        )
        response = {
            "ok": True,
            "objects": [],
            "source": source,
            "digest": hashlib.sha256(source.encode()).hexdigest(),
        }
        return _save(message, response) if op == "save" else response

    def request(self, message):
        if type(message) is not dict:
            return _error("Choose an object workspace action.")
        if message.get("op") in ("stop", "reset"):
            self.close()
            return {"ok": True, "objects": []}
        if not self._busy.acquire(blocking=False):
            return _error(
                "An operation is running. Wait or stop and discard all objects."
            )
        try:
            with self._guard:
                # A fresh call must pass the new worker's approval checks.
                # Merely describing or trying a call cannot consume the draft.
                if self._interrupted and message.get("op") not in ("describe", "call"):
                    return self._recover(message)
            try:
                saving = message.get("op") in ("save", "save_function")
                data = _encode(
                    {"op": "source", "prefix": message.get("prefix", False)}
                    if message.get("op") == "save"
                    else dict(message, op="function_preview")
                    if saving
                    else message
                )
            except (TypeError, ValueError, RecursionError):
                return _error("Enter finite JSON arguments.")
            if len(data) > _MAX_REQUEST:
                return _error("Use less than 256 KiB of input.")
            process, connection = self._start()
            timer = threading.Timer(self.timeout, process.kill)
            timer.start()
            try:
                connection.sendall(data)
                with connection.makefile("rb") as reader:
                    reply = reader.readline(_MAX_REPLY + 1)
                if not reply.endswith(b"\n"):
                    raise EOFError
                response = json.loads(reply)
                checkpoint = response.pop("_completed", None)
                with self._guard:
                    if self._worker is None:
                        raise EOFError
                    if checkpoint is not None and (
                        not self._interrupted or response.get("ok")
                    ):
                        self._interrupted = False
                        self._completed = checkpoint
                return _save(message, response) if saving else response
            finally:
                timer.cancel()
        except (EOFError, OSError, ValueError, RecursionError):
            self._end(discard=False)
            notice = "The object process stopped. Its objects and approvals expired. Nothing was retried."
            if self._interrupted:
                notice += " Export completed Python before a new successful call or reset replaces it."
            return dict(_error(notice), expired=True, objects=[])
        finally:
            self._busy.release()


def _argument(item):
    from ._objects import Ref

    if type(item) is dict:
        if item.keys() == {"$utf8"} and type(item["$utf8"]) is str:
            return item["$utf8"].encode("utf-8")
        if item.keys() == {"$ref"}:
            return Ref(item["$ref"])
        return {key: _argument(value) for key, value in item.items()}
    if type(item) is list:
        return [_argument(value) for value in item]
    return item


def _dispatch(session, objects, message):
    from ._presentation_objects import present, qualified_type, table_view

    op = message.get("op")
    token = message.get("token")
    reply = {"ok": True}
    if op in ("take", "decode"):
        from ._objects import Ref

        if message.get("approval") != "once":
            return _error("Review and approve this conversion once.")
        value = session.value(token)
        if op == "take":
            count = message.get("limit", 20)
            if type(count) is not int or not 1 <= count <= 50:
                return _error("Choose between 1 and 50 items.")
            if present(value)["kind"] != "iterator":
                return _error("Select an iterator.")
            page = session.call(
                "itertools", "islice", [Ref(token), count], {}, approval="once"
            )
            try:
                token = session.call(
                    "builtins",
                    "list",
                    [Ref(page)],
                    {},
                    approval="once",
                    label=message.get("label"),
                )
            finally:
                session.release(page)
        else:
            encoding = message.get("encoding", "utf-8")
            if type(value) is not bytes or encoding not in ("ascii", "utf-8", "hex"):
                return _error("Select bytes and choose UTF-8, ASCII or hex.")
            token = session.invoke(
                token,
                "hex" if encoding == "hex" else "decode",
                [] if encoding == "hex" else [encoding],
                {},
                approval="once",
                label=message.get("label"),
            )
    if op in ("call", "invoke"):
        subject = message.get("module") if op == "call" else token
        method = session.call if op == "call" else session.invoke
        token = method(
            subject,
            message.get("name"),
            _argument(message.get("args", [])),
            _argument(message.get("kwargs", {})),
            revision=message.get("revision"),
            approval=message.get("approval"),
            label=message.get("label"),
        )
    if op in ("call", "invoke", "decode", "take"):
        value, label = session._binding(token)
        objects[token] = {"token": token, "label": label, "type": qualified_type(value)}
    if op in ("call", "invoke", "inspect", "take", "decode"):
        value = session.value(token)
        reply["result"] = {
            **objects[token],
            "members": session.members(token)[:512],
            "preview": table_view(value, message)
            if op == "inspect"
            else present(value),
        }
    elif op == "describe":
        from ._object_description import describe

        reply["description"] = describe(session, message)
    elif op == "history":
        reply["history"] = session.history()
    elif op == "suggestions":
        reply["suggestions"] = session.suggestions(token, message.get("name"))
    elif op in ("function_options", "function_preview"):
        from ._objects import IncompleteSource
        from ._workflow_function import draft

        try:
            source = session.source(
                prefix=message.get("prefix", False), for_function=True
            )
        except IncompleteSource as exc:
            return dict(
                _error(str(exc)), recoverable=exc.recoverable, guarded=exc.guarded
            )
        try:
            reply.update(draft(source, message))
            if op == "function_options" and message.get("prefix") is True:
                reply["options"]["prefix"] = True
        except ValueError as exc:
            return _error(str(exc))
    elif op == "source":
        from ._objects import IncompleteSource

        try:
            reply["source"] = session.source(prefix=message.get("prefix", False))
        except IncompleteSource as exc:
            return dict(_error(str(exc)), recoverable=exc.recoverable)
        reply["digest"] = hashlib.sha256(reply["source"].encode()).hexdigest()
    elif op == "release":
        session.release(token)
        del objects[token]
    elif op == "revoke":
        session.revoke()
    elif op != "list":
        return _error("Choose a supported workspace action.")
    reply["objects"] = list(objects.values())
    return reply


def _serve(fd):
    from ._object_description import ArgumentShapeError, SelectionError
    from ._objects import (
        CallFailed,
        HistoryFull,
        ObjectSession,
        OneTimeRequired,
        SensitiveInput,
        SourceFull,
        StaleSource,
    )

    if sys.platform.startswith("linux"):
        import resource

        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        cap = 2 * 1024**3
        if hard != resource.RLIM_INFINITY:
            cap = min(cap, hard)
        resource.setrlimit(resource.RLIMIT_AS, (cap, hard))
    session = ObjectSession()
    objects = {}
    with socket.socket(fileno=fd) as channel, channel.makefile("rb") as reader:
        for line in reader:
            try:
                message = json.loads(line)
                response = _dispatch(session, objects, message)
                if response.get("ok") and message.get("op") in (
                    "call",
                    "invoke",
                    "take",
                    "decode",
                ):
                    response["_completed"] = session._checkpoint()
                data = _encode(response)
                if len(data) > _MAX_REPLY and "_completed" in response:
                    # Never displace a usable result or describe an older draft as current.
                    response["_completed"] = ""
                    data = _encode(response)
                if len(data) > _MAX_REPLY:
                    data = _encode(
                        _error("Response too large. Inspect a smaller selection.")
                    )
            except Exception as exc:  # noqa: BLE001 - never return arbitrary library exception text
                from ._presentation_objects import type_name

                if type(exc) in (
                    ArgumentShapeError,
                    CallFailed,
                    HistoryFull,
                    OneTimeRequired,
                    SensitiveInput,
                    SourceFull,
                    StaleSource,
                    SelectionError,
                ):
                    message = str(exc)
                elif type(exc) is PermissionError:
                    message = (
                        "Review the selected callable and approve it before running."
                    )
                elif type(exc) is ModuleNotFoundError:
                    message = "Module unavailable. Check your installed packages and dependencies."
                elif (
                    type(exc) is ValueError
                    and exc.args
                    and type(exc.args[0]) is str
                    and exc.args[0].startswith("Unknown or expired reference")
                ):
                    message = "Unknown or expired reference. Select a live object."
                else:
                    message = f"{type_name(exc)}. Check the method, arguments and result name. Inputs may have changed."
                response = _error(message)
                if type(exc) is StaleSource:
                    response["_completed"] = ""
                data = _encode(response)
            channel.sendall(data)


if __name__ == "__main__":
    _serve(int(sys.argv[1]))
