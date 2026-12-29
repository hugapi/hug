"""Synchronous access to the installed hug studio editor, without a listener."""

import json
import os
import subprocess
from collections import deque
from contextlib import suppress
from copy import deepcopy
from pathlib import Path
from threading import Lock

_REQUEST_LIMIT = 256 * 1024
_LAUNCH = (
    "Could not start hug studio. Check that hug and hug-studio are installed together."
)
_DISCONNECTED = (
    "Lost contact with hug studio. "
    "Reopen the project and check the files before saving again."
)


class StudioError(RuntimeError):
    """An editor refusal or a failure communicating with the installed binary."""


def _close(stream):
    with suppress(OSError):
        stream.close()


class Session:
    """One child process per project. Only one request can be in flight."""

    def __init__(self, binary: Path, args: list[str], *, native=False):
        if not binary.is_absolute():
            raise StudioError(_LAUNCH)
        self._requests = Lock()
        self._state = Lock()
        self._phase = None
        self._worker_grace = None
        self._may_run = False
        self._clean_exit = False
        try:
            # Terminal interrupts belong to the editor. Keep the pipe alive while
            # the user decides whether to discard a draft or stop a run.
            group = {}
            if native:
                if os.name == "nt":
                    group["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    group["start_new_session"] = True
            self._child = subprocess.Popen(
                [
                    str(binary),
                    "--studio-native-pipe" if native else "--studio-pipe",
                    *args,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                **group,
            )
        except (OSError, ValueError):
            raise StudioError(_LAUNCH) from None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def request(self, op: str, **payload) -> dict:
        """Send a single UTF-8 JSON line. Never replay an uncertain write."""
        try:
            message = json.dumps(
                {"op": op, **payload},
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            raise StudioError("Use a valid UTF-8 JSON request.") from None
        if len(message) > _REQUEST_LIMIT:
            raise StudioError("The request exceeds 256 KiB. Reduce the draft size.")

        launch = op in ("run", "libraryrun", "adaptive_run", "project_browser_start")
        # Allow Rust to stop the whole process group, including when the
        # request was flushed but the writer has not yet released the pipe.
        worker_grace = None
        if op == "interfacetest":
            worker_grace = 14  # plan only
            if payload.get("trust") is True:
                adapter = payload.get("adapter")
                worker_grace = (
                    84
                    if adapter == "browser"
                    else 34
                    if adapter in ("native", "flutter", "flutter_web", "tui", "mcp")
                    else 19
                )
        elif payload.get("trust") is True:
            worker_grace = {"exampletest": 14, "libraryinspect": 19}.get(op)
        with self._requests:
            with self._state:
                child = self._child
                if child is None:
                    raise StudioError("This hug studio session is closed.")
                self._phase = "sending"
                self._worker_grace = worker_grace
                if launch:
                    # A trusted launch can be under way before its first reply.
                    self._may_run = True
            try:
                child.stdin.write(message + b"\n")
                child.stdin.flush()
                with self._state:
                    if self._child is None:
                        raise StudioError(_DISCONNECTED)
                    self._phase = "starting" if launch else "reading"
                line = child.stdout.readline()
                with self._state:
                    if self._child is None:
                        raise StudioError(_DISCONNECTED)
                if line.endswith(b"\n"):
                    match json.loads(line.decode("utf-8")):
                        case {"ok": True, "result": dict() as result}:
                            if (
                                op in ("runstatus", "stop")
                                and result.get("running") is False
                            ):
                                with self._state:
                                    self._may_run = False
                            return result
                        case {"ok": False, "error": str() as error}:
                            raise StudioError(error)
            except (OSError, ValueError, RecursionError):
                pass
            finally:
                with self._state:
                    phase, self._phase = self._phase, None
                    self._worker_grace = None
                    interrupted = self._child is None
                if interrupted:
                    # Close handles held by this thread only once its I/O returns.
                    if phase == "sending":
                        _close(child.stdin)
                    _close(child.stdout)
            # A partial reply can no longer be paired with a later request.
            self.close()
            raise StudioError(_DISCONNECTED)

    def close(self):
        """Signal EOF so the editor can stop any child it owns, then reap it."""
        self._shutdown(5)

    def interrupt(self) -> bool:
        """Stop a stalled read after the window has ruled out a pending save.

        False means the editor did not confirm a clean exit. An application
        started by a trusted run may then need to be stopped separately.
        """
        return self._shutdown(0.25)

    def _shutdown(self, grace: float) -> bool:
        # Never acquire the request lock here. The worker might be stuck in
        # read or write while holding it. Seal the session before signalling EOF.
        with self._state:
            child, self._child = self._child, None
            if child is None:
                return self._clean_exit
            phase = self._phase
            if self._worker_grace is not None:
                grace = self._worker_grace
            elif self._may_run:
                # Rust owns the application group. Let it finish startup
                # (up to 8s) and its own graceful stop (up to 3s).
                grace = 12 if phase == "starting" else max(grace, 4)

        # Buffered pipe close waits on concurrent I/O. The sender will close
        # stdin after flushing, or unwind when the timeout kills the child.
        if phase != "sending":
            _close(child.stdin)
        if phase is None:
            _close(child.stdout)
        try:
            status = child.wait(timeout=grace)
        except (OSError, subprocess.TimeoutExpired):
            with suppress(OSError):
                child.kill()
            with suppress(OSError, subprocess.TimeoutExpired):
                child.wait(timeout=1)
            return False
        with self._state:
            self._clean_exit = status == 0
            return self._clean_exit


class Draft:
    """Local form overrides or a page's complete list of layout edits."""

    def __init__(self, opened: dict):
        self.opened = deepcopy(opened)
        self._initial = deepcopy(self.opened.get("overrides", {}))
        self._current = self._initial
        self._undo = deque(maxlen=150)
        self._redo = []
        self._group = None

    @property
    def overrides(self) -> dict:
        """Return a snapshot the caller can edit before passing it to set()."""
        return deepcopy(self._current)

    @property
    def dirty(self) -> bool:
        return self._current != self._initial

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def set(self, overrides: dict, group: str | None = None):
        """Replace the whole draft. Group consecutive changes to one input."""
        if overrides == self._current:
            return
        if group is None or group != self._group:
            self._undo.append(self._current)
        self._group = group
        self._redo.clear()
        self._current = deepcopy(overrides)

    def end_group(self):
        self._group = None

    def undo(self):
        self.end_group()
        if self._undo:
            self._redo.append(self._current)
            self._current = self._undo.pop()

    def redo(self):
        self.end_group()
        if self._redo:
            self._undo.append(self._current)
            self._current = self._redo.pop()

    def reset(self):
        """Restore inferred defaults as an undoable edit."""
        self.end_group()
        self.set({"edits": []} if "edits" in self._initial else {})
