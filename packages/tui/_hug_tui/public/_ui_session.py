"""Component views inside the ordinary open/request/reply transport."""

import inspect
import secrets
import threading
import time
from contextlib import suppress

from hug._errors import InputError, public_correction

try:
    from ._components import Form, _Success
except ModuleNotFoundError as error:
    if error.name != "hug._components":
        raise

    class _Success:
        pass

    class Form:
        """A form inside a page is part of hug-dev. Use hug.tui.form here."""


from ._ui import Node, Style, _check


def _deferred(function):
    return (
        inspect.iscoroutinefunction(function)
        or inspect.isgeneratorfunction(function)
        or inspect.isasyncgenfunction(function)
    )


def _sync(value):
    if inspect.isgenerator(value) or inspect.isasyncgen(value):
        raise TypeError("Component actions must finish without yielding")
    if inspect.isawaitable(value):
        if inspect.iscoroutine(value):
            value.close()
        raise TypeError("Use synchronous component actions")
    return value


def _form(form):
    # The core wheel includes the same page adapter as the prebuilt clients.
    from . import _app_session, rendering

    if form.navigate_on_success or _deferred(form.function):
        raise ValueError("Use a synchronous form without navigation in ui.page")
    plan = rendering.describe(lambda: form, _sync, rendering.handler, desktop=True)()
    description = _app_session.Session().component(plan)
    fields = description["fields"]
    if any(
        f.get("reference") or f["kind"] in ("strings", "records", "file")
        for f in fields
    ):
        raise ValueError("Use scalar fields in component forms")
    return Node(
        "form", key=description["id"], props=description, callback=form.function
    ), plan[2][0]


def _inputs(fields, values):
    # The native page plan handles missing fields, constraints and conversion.
    controls = {f["name"]: f for f in fields}
    if type(values) is not dict or not values.keys() <= controls.keys():
        raise ValueError
    inputs = {}
    for name, value in values.items():
        field = controls[name]
        if value is None and field["nullable"]:
            inputs["_hug_null." + name] = "true"
        elif field["kind"] == "bool" and type(value) is bool:
            inputs[name] = "true" if value else "false"
        elif field["kind"] != "bool" and type(value) is str:
            inputs[name] = value
        else:
            raise ValueError
    return inputs


def _unchanged(old, node, *, delivery=False):
    """Never call application equality or disclose bound arguments."""
    if (
        old is None
        or old.label != node.label
        or old.kind != node.kind
        or (node.kind == "form" and old.props != node.props)
        or (node.kind == "checkbox" and not delivery and old.props != node.props)
        or old.event != node.event
    ):
        return False
    before, after = old.callback, node.callback
    if before is not after and not (
        # Built-in bound methods such as list.append are recreated on lookup.
        (
            delivery
            and inspect.isbuiltin(before)
            and inspect.isbuiltin(after)
            and before.__self__ is after.__self__
            and before == after
        )
        or inspect.ismethod(before)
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
        self.forms = {}
        self.connections = {}
        self.revision = 0
        self.token = secrets.token_hex(24)
        try:
            self._render()
        except Exception:
            self.close()
            raise

    def _render(self, success=None):
        keys = set()
        shortcuts = set()
        actions = {}
        generations = {}

        sources = {}
        displays = []
        forms = {}
        version = 1

        def project(node):
            nonlocal version
            if type(node) is Form:
                event = node.success
                node, prepared = _form(node)
                sources[event] = node.key
                forms[node.key] = prepared
            elif type(node) is Node and node.kind == "form":
                raise ValueError("Use hug.form to declare a form")
            if (
                type(node) is not Node
                or type(node.style) is not Style
                or type(node.label) is not str
            ):
                raise ValueError("Expected a ui component with public text")
            if node.kind in ("form", "checkbox"):
                version = 2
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
                if key is None or _deferred(node.callback):
                    raise ValueError("Use a keyed synchronous action")
                actions[key] = node
                generations[key] = (
                    self.generations[key]
                    if _unchanged(self.actions.get(key), node)
                    else self.revision
                )
            if node.kind in ("form", "button", "checkbox", "custom") and key:
                sources[key] = key
            result = {
                "kind": node.kind,
                "key": key,
                "label": node.label,
                "props": node.props,
                "style": {k: v for k, v in vars(node.style).items() if v is not None},
                "enabled": node.callback is not None,
                "binding": generations.get(key),
                "change": dict(node.event) if node.callback is not None else None,
                "shortcuts": list(node.shortcuts),
            }
            if node.refresh_on:
                if node.kind != "display" or not key or _deferred(node.read):
                    raise ValueError(
                        "Link only keyed displays with synchronous readers"
                    )
                displays.append((node, result))
            result["children"] = [project(child) for child in node.children]
            return result

        if self.closed:
            raise RuntimeError("Session closed")
        tree = project(self.view(self.state))
        if self.closed:
            raise RuntimeError("Session closed")
        connections = {}
        for display, result in displays:
            triggers = []
            for source in display.refresh_on:
                if type(source) not in (str, _Success) or source not in sources:
                    raise ValueError("Use a control key or form.success on this page")
                if sources[source] in triggers:
                    raise ValueError("Link each source to a display only once")
                triggers.append(sources[source])
            connections[display.key] = tuple(triggers)
        # A reused key cannot deliver success to a different action. A changed
        # checked value is an expected result of the same checkbox action.
        if success is not None and (
            success not in actions
            or not _unchanged(self.actions[success], actions[success], delivery=True)
        ):
            success = None
        # A newly attached or removed edge cannot consume a previous event.
        for display, result in displays:
            if success in connections[display.key] and success in self.connections.get(
                display.key, ()
            ):
                try:
                    text = _sync(display.read(success))
                    if text is not None:
                        if type(text) is not str:
                            raise TypeError("Expected public text")
                        result["label"] = text
                except Exception:  # noqa: BLE001 - isolate read failures after commit
                    result["label"] = "Action completed. Refresh unavailable."
                if self.closed:
                    raise RuntimeError("Session closed")
        self.connections = connections
        self.root = {
            "kind": "components",
            "version": version,
            "session": self.token,
            "revision": self.revision,
            "tree": tree,
        }
        self.forms = forms
        self.actions = actions
        self.generations = generations

    def respond(self, message):
        with self.lock:
            if (
                self.closed
                or self.root["revision"] != self.revision
                or type(message) is not dict
            ):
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
            form = self.forms.get(node.key)
            try:
                values = message["payload"]
                payload = (
                    _inputs(node.props["fields"], values)
                    if form is not None
                    else _check(node.event, values)
                )
            except ValueError:
                return {"denied": True}
            self.revision += 1
            response = {}
            try:
                if form is not None:
                    reply = form.submit(payload)
                    if reply["status"] == "invalid":
                        response["form"] = {
                            "error": "Check your submission.",
                            "errors": reply["errors"],
                        }
                    elif reply["status"] == "ok":
                        # Only the new view projects application data.
                        response["form"] = {"result": "Saved"}
                    else:
                        raise ValueError
                else:
                    try:
                        _sync(node.callback(*node.args, **payload))
                    except InputError as error:
                        correction = public_correction(error)
                        if (
                            not correction
                            or not correction[0].isidentifier()
                            or correction[0].startswith("_")
                        ):
                            raise
                        response["correction"] = correction[1]
            except Exception:  # noqa: BLE001 - suppress private application failures
                self.close()
                return {"error": "Outcome unknown. Check before reopening."}
            try:
                completed = (
                    "correction" not in response
                    and "errors" not in response.get("form", {})
                )
                self._render(node.key if completed else None)
            except Exception:  # noqa: BLE001 - never repeat a completed write
                self.close()
                return {
                    "error": "View unavailable.",
                    "completed": completed,
                }
            return {"root": self.root, **response}

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.actions.clear()
            self.forms.clear()
            self.connections = {}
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
