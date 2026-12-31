"""Component v1 inside the ordinary open/request/reply transport."""

import inspect
import secrets
import threading

from ._ui import Node, Style, _check


class Session:
    def __init__(self, view):
        self.view = view
        self.state = view.__hug_state__()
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
            return {
                "kind": node.kind,
                "key": key,
                "label": node.label,
                "props": node.props,
                "style": {k: v for k, v in vars(node.style).items() if v is not None},
                "enabled": node.callback is not None,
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
                _check(node.event, message["payload"])
            except ValueError:
                return {"denied": True}
            self.revision += 1
            try:
                node.callback(*node.args, **message["payload"])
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
            dispose = getattr(self.state, "dispose", None)
            if dispose:
                dispose()


class Windows:
    """One state per open, even when several tabs use the same launch URL."""

    def __init__(self, view):
        self.view = view
        self.clients = {}
        self.lock = threading.Lock()

    def respond(self, message):
        if type(message) is not dict:
            return {"denied": True}
        if message == {"action": "open"}:
            with self.lock:
                if len(self.clients) >= 64:
                    return {"denied": True}
                client = Session(self.view)
                self.clients[client.token] = client
                return client.respond(message)
        token = message.get("session")
        if type(token) is not str:
            return {"denied": True}
        with self.lock:
            client = self.clients.get(token)
        if not client:
            return {"denied": True}
        result = client.respond(message)
        if client.closed:
            with self.lock:
                self.clients.pop(token, None)
        return result

    def close(self):
        for client in self.clients.values():
            client.close()
        self.clients.clear()
