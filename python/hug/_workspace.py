"""Private, local explorer session. Only the child holds live Python values.

This is a resource and lifetime boundary for explicitly trusted code. It is
not a sandbox. Never route public HTTP or MCP calls to this worker.
"""

import json
import os
import socket
import subprocess
import sys
import threading

_MAX_REQUEST = 256 * 1024
_MAX_REPLY = 4 * 1024 * 1024


def _error(message):
    return {"ok": False, "error": message}


def _encode(message):
    return json.dumps(message, allow_nan=False, separators=(",", ":")).encode() + b"\n"


class Workspace:
    """Start lazily, run at most one operation, and never replay after failure."""

    def __init__(self, timeout=30):
        self.timeout = timeout
        self._busy = threading.Lock()
        self._guard = threading.Lock()
        self._worker = None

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
        with self._guard:
            if self._worker:
                process, connection = self._worker
                self._worker = None
                connection.close()
                process.kill()
                process.wait()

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
            try:
                data = _encode(message)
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
                return json.loads(reply)
            finally:
                timer.cancel()
        except (EOFError, OSError, ValueError, RecursionError):
            self.close()
            return _error(
                "The object process stopped. Its objects and approvals expired. Nothing was retried."
            )
        finally:
            self._busy.release()


def _argument(item):
    from ._objects import Ref

    if type(item) is dict:
        if item.keys() == {"$ref"}:
            return Ref(item["$ref"])
        return {key: _argument(value) for key, value in item.items()}
    if type(item) is list:
        return [_argument(value) for value in item]
    return item


def _dispatch(session, objects, message):
    from ._presentation_objects import present, qualified_type

    op = message.get("op")
    token = message.get("token")
    reply = {"ok": True}
    if op in ("call", "invoke"):
        subject = message.get("module") if op == "call" else token
        method = session.call if op == "call" else session.invoke
        token = method(
            subject,
            message.get("name"),
            _argument(message.get("args", [])),
            _argument(message.get("kwargs", {})),
            approval=message.get("approval"),
            label=message.get("label"),
        )
        value, label = session._binding(token)
        objects[token] = {"token": token, "label": label, "type": qualified_type(value)}
    if op in ("call", "invoke", "inspect"):
        value = session.value(token)
        reply["result"] = {
            **objects[token],
            "members": session.members(token)[:512],
            "preview": present(
                value, offset=message.get("offset", 0), limit=message.get("limit", 20)
            ),
        }
    elif op == "history":
        reply["history"] = session.history()
    elif op == "suggestions":
        reply["suggestions"] = session.suggestions(token, message.get("name"))
    elif op == "source":
        reply["source"] = session.source()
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
    from ._objects import ObjectSession, OneTimeRequired, SensitiveInput, StaleSource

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
                response = _dispatch(session, objects, json.loads(line))
                data = _encode(response)
                if len(data) > _MAX_REPLY:
                    data = _encode(
                        _error("Response too large. Inspect a smaller selection.")
                    )
            except Exception as exc:  # noqa: BLE001 - never return arbitrary library exception text
                from ._presentation_objects import type_name

                if type(exc) in (OneTimeRequired, SensitiveInput, StaleSource):
                    message = str(exc)
                elif (
                    type(exc) is RuntimeError
                    and line
                    and json.loads(line).get("op") == "source"
                ):
                    message = "A failed operation may have changed live objects. Reset before exporting."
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
                data = _encode(_error(message))
            channel.sendall(data)


if __name__ == "__main__":
    _serve(int(sys.argv[1]))
