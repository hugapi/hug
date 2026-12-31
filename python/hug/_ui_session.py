"""Component v1 inside the ordinary open/request/reply transport."""

import inspect
import secrets
import threading
import time
from contextlib import suppress

from ._ui import Node, Style, _check


def _unchanged(old, node):
    """Never call application equality or disclose bound arguments."""
    if (
        old is None
        or old.label != node.label
        or old.kind != node.kind
        or old.event != node.event
    ):
        return False
    before, after = old.callback, node.callback
    if before is not after and not (
        inspect.ismethod(before)
        and inspect.ismethod(after)
        and before.__self__ is after.__self__
        and before.__func__ is after.__func__
    ):
        return False
    return len(old.args) == len(node.args) and all(
        type(a) is type(b) and type(a) in (str, int, float, bool, type(None)) and a == b
        for a, b in zip(old.args, node.args, strict=True)
    )


class Session:
    def __init__(self, view, *, state=None):
        self.view = view
        factory = view.__hug_state__ if state is None else state
        if factory is None:
            raise ValueError("Specify state= for a view with multiple factories")
        self.state = factory()
        self.last_used = time.monotonic()
        self.generations = {}
        self.lock = threading.RLock()
        self.closed = False
        self.actions = {}
        self.revision = 0
        self.token = secrets.token_hex(24)
        try:
            self._render()
        except Exception:
            self.close()
            raise

    def _render(self):
        keys = set()
        shortcuts = set()
        actions = {}
        generations = {}

        def project(node):
            if (
                type(node) is not Node
                or type(node.style) is not Style
                or type(node.label) is not str
            ):
                raise ValueError("Expected a ui component with public text")
            key = node.key
            if key is not None:
                if type(key) is not str or not key or key in keys:
                    raise ValueError("Give each component a unique key")
                keys.add(key)
            for name in node.shortcuts:
                if type(name) is not str or not name or name.lower() in shortcuts:
                    raise ValueError("Use unique shortcuts")
                shortcuts.add(name.lower())
            if node.callback is not None:
                if key is None or inspect.iscoroutinefunction(node.callback):
                    raise ValueError("Use a keyed synchronous action")
                actions[key] = node
                generations[key] = (
                    self.generations[key]
                    if _unchanged(self.actions.get(key), node)
                    else self.revision
                )
            return {
                "kind": node.kind,
                "key": key,
                "label": node.label,
                "props": node.props,
                "style": {k: v for k, v in vars(node.style).items() if v is not None},
                "enabled": node.callback is not None,
                "binding": generations.get(key),
                "change": dict(node.event) if node.callback is not None else None,
                "shortcuts": list(node.shortcuts),
                "children": [project(child) for child in node.children],
            }

        tree = project(self.view(self.state))
        self.root = {
            "kind": "components",
            "version": 1,
            "session": self.token,
            "revision": self.revision,
            "tree": tree,
        }
        self.actions = actions
        self.generations = generations

    def respond(self, message):
        with self.lock:
            if self.closed or type(message) is not dict:
                return {"denied": True}
            if message == {"action": "open"}:
                return {"root": self.root}
            if (
                type(message.get("session")) is not str
                or message["session"] != self.token
            ):
                return {"denied": True}
            if message == {"action": "dispose", "session": self.token}:
                self.close()
                return {"closed": True}
            if (
                message.keys() != {"action", "session", "revision", "id", "payload"}
                or message["action"] != "change"
                or type(message["revision"]) is not int
                or message["revision"] != self.revision
                or type(message["id"]) is not str
                or message["id"] not in self.actions
            ):
                return {"denied": True}
            node = self.actions[message["id"]]
            try:
                payload = _check(node.event, message["payload"])
            except ValueError:
                return {"denied": True}
            self.revision += 1
            try:
                result = node.callback(*node.args, **payload)
                if inspect.isawaitable(result):
                    if inspect.iscoroutine(result):
                        result.close()
                    raise TypeError("Use synchronous component actions")
                self._render()
            except Exception:  # noqa: BLE001 - suppress private application failures
                self.close()
                return {"error": "Outcome unknown. Check before reopening."}
            return {"root": self.root}

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.actions.clear()
            with suppress(
                Exception
            ):  # Cleanup failures must not retain other sessions.
                dispose = getattr(self.state, "dispose", None)
                if dispose:
                    dispose()


class Windows:
    """One state per open, even when several tabs use the same launch URL."""

    def __init__(self, view, *, state=None):
        self.view = view
        self.factory = state
        self.clients = {}
        self.opening = 0
        self.closed = False
        self.lock = threading.Lock()

    def expire(self):
        cutoff = time.monotonic() - 3600
        with self.lock:
            expired = [
                self.clients.pop(k)
                for k, c in list(self.clients.items())
                if c.last_used < cutoff
            ]
        for client in expired:
            client.close()

    def respond(self, message):
        if type(message) is not dict:
            return {"denied": True}
        self.expire()
        if message == {"action": "open"}:
            with self.lock:
                if self.closed or len(self.clients) + self.opening >= 64:
                    return {"denied": True}
                self.opening += 1
            # Neither the factory nor the first projection may stall other tabs.
            client = None
            try:
                client = Session(self.view, state=self.factory)
            finally:
                with self.lock:
                    self.opening -= 1
                    accepted = not self.closed
                    if accepted and client is not None:
                        self.clients[client.token] = client
            if not accepted:
                client.close()
                return {"denied": True}
            return client.respond(message)
        token = message.get("session")
        if type(token) is not str:
            return {"denied": True}
        with self.lock:
            client = self.clients.get(token)
            if client is None:
                return {"denied": True}
            client.last_used = time.monotonic()
        result = client.respond(message)
        if client.closed:
            with self.lock:
                self.clients.pop(token, None)
        return result

    def close(self):
        with self.lock:
            self.closed = True
            clients, self.clients = self.clients, {}
        for client in clients.values():
            client.close()
