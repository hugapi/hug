"""Cell layout and interaction. No tty ownership or implicit application calls."""

from __future__ import annotations

import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Protocol

from ._ui import _check

LIMIT = 4096


def clusters(text):
    current = ""
    for ch in str(text):
        if not ch.isprintable():
            ch = " "
        if unicodedata.category(ch) in ("Mn", "Me", "Mc"):
            current = (current or " ") + ch
        else:
            if current:
                yield current
            current = ch
    if current:
        yield current


def _mark(ch):
    return unicodedata.category(ch) in ("Mn", "Me", "Mc")


def shift(text, pos, direction):
    """Move one character together with its combining marks."""
    pos += direction
    while 0 < pos < len(text) and _mark(text[pos]):
        pos += direction
    return max(0, min(len(text), pos))


def shift_line(text, pos, direction):
    """Move between lines without landing inside a combined character."""
    start = text.rfind("\n", 0, pos) + 1
    if direction < 0:
        if not start:
            return pos
        first = text.rfind("\n", 0, start - 1) + 1
        last = start - 1
    else:
        first = text.find("\n", pos) + 1
        if not first:
            return pos
        last = (text + "\n").find("\n", first)
    target = min(first + pos - start, last)
    while first < target < last and _mark(text[target]):
        target -= 1
    return target


def clip(text, limit, ascii_only=False):
    if limit <= 0:
        return "", 0
    if isinstance(text, str) and text.isascii() and text.isprintable():
        return text[:limit], min(limit, len(text))
    result = []
    used = 0
    for part in clusters(text):
        if ascii_only and not part.isascii():
            part = {
                "÷": "/",
                "×": "*",
                "−": "-",
                "±": "+/-",
                "│": "|",
                "─": "-",
                "↵": "\\n",
                "→": "\\t",
            }.get(part, "?")
        size = (
            len(part)
            if ascii_only
            else 1 + (unicodedata.east_asian_width(part[0]) in "WF")
        )
        if used + size > limit:
            break
        result.append(part)
        used += size
    return "".join(result), used


def fold(text, width, ascii_only=False):
    """Wrap public messages by cells, splitting only words wider than a row."""
    rows = [""]
    for word in str(text).split():
        joined = (rows[-1] + " " + word).lstrip()
        if clip(joined, len(joined) * 3, ascii_only)[1] <= width:
            rows[-1] = joined
            continue
        if rows[-1]:
            rows.append("")
        for part in clusters(word):
            wider = rows[-1] + part
            if rows[-1] and clip(wider, len(wider) * 3, ascii_only)[1] > width:
                rows.append("")
            rows[-1] += part
    return rows


def form_inputs(fields, draft):
    """Encode selected defaults without changing the draft or its Reset controls."""
    inputs = dict(draft)
    for item in fields:
        name = item["name"]
        if name in draft:
            if item["kind"] == "records":
                inputs[name] = [
                    form_inputs(item["item_fields"], row) for row in draft[name]
                ]
            continue
        # The form binder treats absent checkboxes as unchecked and requires
        # an explicit null selection. Other missing values use Python defaults.
        if item.get("required") is False:
            if item.get("nullable") and item["default"] is None:
                inputs[name] = None
            elif item["kind"] == "bool" and item["default"] is True:
                inputs[name] = True
    return inputs


class Draft:
    """Unsent form text. It is never part of a session snapshot."""

    def __init__(self, node):
        self.binding = node["binding"]
        self.form = node["props"]
        self.values = {}
        self.errors = {}
        self.message = ""

    def value(self, field):
        return self.values.get(field["name"], field["default"])

    def null(self, field):
        """Distinguish a selected null from a required field not yet filled."""
        return self.value(field) is None and (
            field["name"] in self.values
            or (field["nullable"] and not field["required"])
        )

    def shown(self, field):
        value = self.value(field)
        if value is None:
            if self.null(field):
                return "null"
            return "required" if field["required"] else "optional"
        if field["kind"] == "bool":
            return "[x]" if str(value).lower() == "true" else "[ ]"
        return str(value).replace("\n", "↵").replace("\t", "→")

    def change(self, name, value):
        self.values[name] = value
        self.errors.pop(name, None)
        self.message = ""

    def settle(self, reply):
        """Apply a definite reply and return the field that needs attention."""
        names = [f["name"] for f in self.form["fields"]]
        self.errors = {k: v for k, v in reply.get("errors", {}).items() if k in names}
        other = [v for k, v in reply.get("errors", {}).items() if k not in names]
        self.message = " ".join([reply.get("error") or reply["result"], *other])
        if "result" not in reply:
            return next((n for n in names if n in self.errors), None)
        for name in self.form["clear_on_success"] or ():
            self.values.pop(name, None)
        return self.form["focus_on_success"]


@dataclass(frozen=True)
class Options:
    """An explicit page layer. Derive another with .with_changes(), reset with Options()."""

    compact: bool = False
    vim: bool = False
    border: bool = True
    keys: Mapping[str, str] = field(default_factory=dict)
    columns: Mapping[str, int] = field(default_factory=dict)
    results: Mapping[str, Callable[[str], str]] = field(default_factory=dict)
    widgets: Mapping[str, Callable[[], Widget]] = field(default_factory=dict)
    title: str = "Hug"

    def with_changes(self, **values):
        return replace(self, **values)


def configure(options: Options):
    def attach(view):
        view.__hug_terminal__ = options
        return view

    return attach


@dataclass(frozen=True)
class Span:
    x: int
    y: int
    text: str
    tone: str = "normal"


class Canvas:
    """Local, clipped drawing commands. Targets belong to this control only."""

    def __init__(self, width, height, ascii_only=False):
        self.width = width
        self.height = height
        self.ascii_only = ascii_only
        self.spans = []
        self.targets = []

    def write(self, x: int, y: int, text: str, tone: str = "normal"):
        if 0 <= x < self.width and 0 <= y < self.height:
            self.spans.append(
                Span(x, y, clip(text, self.width - x, self.ascii_only)[0], tone)
            )

    def target(self, x: int, y: int, width: int, key: str):
        if 0 <= x < self.width and 0 <= y < self.height and width > 0:
            self.targets.append((x, y, min(width, self.width - x), key))


class Widget(Protocol):
    interval: float | None

    def measure(self, width: int, props: dict) -> int: ...
    def paint(self, canvas: Canvas, props: dict, focused: bool, now: float) -> None: ...
    def key(self, key: str, props: dict) -> dict | None: ...
    def close(self) -> None: ...


def fuzzy(query, text):
    chars = iter(text.casefold())
    return all(c in chars for c in query.casefold())


class View:
    """Use from a foreign loop. Call frame after input and on the requested interval."""

    def __init__(self, session, options=None, *, ascii_only=False):
        self.session = session
        self.options = options or Options()
        self.ascii_only = ascii_only
        self.widgets = {}
        self.focus = None
        self.top = 0
        self.follow = True
        self.query = None
        self.choice = 0
        self.hits = []
        self.controls = {}
        self.interval = None
        self.positions = {}
        self.height = 0
        self.root = None
        self.error = ""
        self.notice = ""
        self.drafts = {}
        self.editing = None
        self.text = ""
        self.pos = 0
        self.picker = None
        self.explicit_focus = False
        self.too_small = False
        self._accept(session.respond({"action": "open"}))

    def _accept(self, reply):
        root = reply.get("root", {})
        self.hits = []
        self.controls = {}
        self.positions = {}
        if (
            root.get("kind") != "components"
            or root.get("version") not in (1, 2)
            or (
                self.root
                and (
                    root["session"] != self.root["session"]
                    or root["revision"] != self.root["revision"] + 1
                )
            )
        ):
            self.error = (
                "Access ended"
                if reply.get("denied")
                else "Action completed, but the view could not refresh. Reopen to check."
                if reply.get("completed")
                else "Outcome unknown. Check before reopening."
            )
            self.close()
            return
        self.root = root
        self.started = time.monotonic()
        self.follow = True
        self.interval = None
        live = set()
        drafts = {}

        def collect(node):
            key = node["key"]
            if node["kind"] == "clock":
                self.interval = min(1, self.interval or 1)
            if node["kind"] == "custom":
                props = node["props"]
                name = props["name"]
                factory = self.options.widgets.get(name)
                if factory and "tui" in props["targets"]:
                    live.add((key, name))
                    if (key, name) not in self.widgets:
                        self.widgets[key, name] = factory()
                    widget = self.widgets[key, name]
                    if widget.interval:
                        self.interval = min(
                            self.interval or 60, max(0.05, widget.interval)
                        )
                    if node["enabled"]:
                        self.controls[key] = node
            elif node["kind"] == "form":
                draft = self.drafts.get(key)
                if draft is None or draft.binding != node["binding"]:
                    draft = Draft(node)
                drafts[key] = draft
                for name, kind, label, item in self._parts(draft):
                    self.controls[key, name, kind] = {
                        "kind": kind,
                        "label": label,
                        "shortcuts": [],
                        "field": item,
                    }
            elif node["kind"] in ("button", "checkbox") and node["enabled"]:
                self.controls[key] = node
            for child in node["children"]:
                collect(child)

        try:
            collect(root["tree"])
            for tag in self.widgets.keys() - live:
                self.widgets.pop(tag).close()
        except BaseException:
            self.close()
            raise
        self.drafts = drafts
        self.notice = reply.get("correction", "")
        if self.focus not in self.controls:
            self.explicit_focus = False
            self.focus = next(iter(self.controls), None)

    @staticmethod
    def _parts(draft):
        for item in draft.form["fields"]:
            name = item["name"]
            yield name, "field", item["label"], item
            if item["nullable"]:
                yield name, "null", item["label"] + " · null", item
        yield None, "submit", draft.form["button"], None

    def close(self):
        root, self.root = self.root, None
        self.drafts = {}
        self.editing = self.picker = None
        self.text = ""
        self.hits = []
        self.controls = {}
        self.focus = self.query = None
        self.positions = {}
        self.regions = []
        self.lines = []
        self.interval = None
        from contextlib import ExitStack

        with ExitStack() as stack:
            if root:
                stack.callback(
                    self.session.respond,
                    {"action": "dispose", "session": root["session"]},
                )
            while self.widgets:
                stack.callback(self.widgets.popitem()[1].close)

    def _activate(self, key, event):
        node = self.controls[key]
        payload = {}
        if node["kind"] in ("field", "null", "submit"):
            return self._form(key, node)
        if node["kind"] == "checkbox":
            payload = {"checked": not node["props"]["checked"]}
        elif node["kind"] == "custom":
            props = node["props"]
            payload = self.widgets[key, props["name"]].key(event, dict(props["values"]))
            if payload is None:
                return None
            try:
                payload = _check(node["change"], payload)
            except ValueError:
                self.notice = "Invalid widget event"
                return True
        self.focus = key
        self.follow = True
        self._send(key, payload)
        return True

    def _send(self, key, payload):
        self.notice = ""
        message = {
            "action": "change",
            "id": key,
            "payload": payload,
            "session": self.root["session"],
            "revision": self.root["revision"],
        }
        reply = self.session.respond(message)
        self._accept(reply)
        return reply

    def _form(self, key, node):
        """Edit locally. Only submit sends a draft, once per activation."""
        form, name, kind = key
        draft = self.drafts[form]
        field = node["field"]
        self.focus = key
        self.follow = True
        self.notice = ""
        if kind == "submit":
            if prompt := draft.form.get("confirmation"):
                self._pick(
                    prompt,
                    [(False, "Cancel"), (True, node["label"])],
                    lambda approved: approved is True and self._submit(form),
                )
            else:
                self._submit(form)
        elif kind == "null":
            if draft.null(field):
                draft.change(name, None)
                draft.values.pop(name)
                # A required field returns to unset. Never invent its value.
                if draft.null(field):
                    if field["choices"]:
                        self._choices(name, field, draft)
                    else:
                        draft.values[name] = False if field["kind"] == "bool" else ""
            else:
                draft.change(name, None)
        elif field["kind"] == "bool":
            draft.change(name, str(draft.value(field)).lower() != "true")
        elif field["choices"]:
            self._choices(name, field, draft)
        else:
            value = draft.value(field)
            self.editing = key
            self.text = "" if value is None else str(value)
            self.pos = len(self.text)
        return True

    def _choices(self, name, field, draft):
        self._pick(
            field["label"],
            [(str(v), str(v)) for v in field["choices"]],
            partial(draft.change, name),
        )

    def _submit(self, form):
        draft = self.drafts[form]
        reply = self._send(form, form_inputs(draft.form["fields"], draft.values))
        # The new view may replace or remove a form that just succeeded.
        draft = self.drafts.get(form)
        if draft and "form" in reply:
            target = (form, draft.settle(reply["form"]), "field")
            if target in self.controls:
                self.focus = target
                self.explicit_focus = True

    def _pick(self, title, choices, done):
        self.picker = (title, choices, done)
        self.opened = time.monotonic()
        self._find("")

    def _find(self, query):
        """Enter or leave an overlay. Old pointer targets never carry over."""
        self.query = query
        self.choice = 0
        self.hits = []

    def _keep(self):
        if self.editing is not None:
            form, name, _ = self.editing
            draft = self.drafts[form]
            field = self.controls[self.editing]["field"]
            old = draft.value(field)
            if self.text != ("" if old is None else str(old)):
                draft.change(name, self.text)
            self.editing = None
            self.text = ""

    @property
    def paste_limit(self):
        """Remaining characters while a field owns text input, otherwise None."""
        if self.editing is None or self.too_small:
            return None
        return max(0, LIMIT - len(self.text))

    def paste(self, text):
        """Insert literal text into the active field. Never run it as keys."""
        if self.paste_limit is None:
            return
        text = text and text.replace("\r\n", "\n").replace("\r", "\n")
        if (
            text is None
            or len(text) > self.paste_limit
            or not all(ch.isprintable() or ch in "\t\n" for ch in text)
        ):
            self.notice = "Paste rejected. Check length and controls."
            return
        self.notice = ""
        self.text = self.text[: self.pos] + text + self.text[self.pos :]
        self.pos += len(text)

    def _edit(self, key):
        before, after = self.text[: self.pos], self.text[self.pos :]
        self.notice = ""
        if key == "Escape":
            self.editing = None
            self.text = ""
        elif key == "Enter":
            keys = list(self.controls)
            following = keys[keys.index(self.editing) + 1]
            if self.controls[following]["kind"] == "null":
                following = keys[keys.index(following) + 1]
            self._keep()
            self.focus = following
            self.explicit_focus = self.follow = True
        elif key == "Backspace" and before:
            self.pos = shift(self.text, self.pos, -1)
            self.text = self.text[: self.pos] + after
        elif key == "Delete" and after:
            self.text = before + self.text[shift(self.text, self.pos, 1) :]
        elif key in ("Left", "Right"):
            self.pos = shift(self.text, self.pos, 1 if key == "Right" else -1)
        elif key == "Home":
            self.pos = before.rfind("\n") + 1
        elif key == "End":
            self.pos += len(after.partition("\n")[0])
        elif key in ("Up", "Down"):
            self.pos = shift_line(self.text, self.pos, 1 if key == "Down" else -1)
        elif key == "F4" or (len(key) == 1 and key.isprintable()):
            if len(self.text) >= LIMIT:
                self.notice = "Maximum text length reached."
            else:
                self.text = before + ("\n" if key == "F4" else key) + after
                self.pos += 1
        return True

    def matches(self):
        if self.picker:
            return [
                value for value, label in self.picker[1] if fuzzy(self.query, label)
            ]
        return [
            key
            for key, node in self.controls.items()
            if fuzzy(
                self.query or "", node["label"] + " " + " ".join(node["shortcuts"])
            )
        ]

    def _choose(self, value):
        picker, self.picker = self.picker, None
        self._find(None)
        self.explicit_focus = self.follow = True
        if picker:
            picker[2](value)
        else:
            self.focus = value

    def key(self, key, *, embedded=False):
        """True consumes a key, None bubbles to the host, False requests exit."""
        if self.too_small:
            if self.picker and key == "Escape":
                # Cancel an unreadable question without losing the draft.
                self.picker = None
                self._find(None)
                return True
            return False if key in ("q", "Escape") else None
        if not self.root:
            return False
        if self.query is not None:
            matches = self.matches()
            if key == "Escape":
                self.picker = None
                self._find(None)
            elif key == "Enter" and matches:
                self._choose(matches[self.choice % len(matches)])
            elif key in ("Up", "Down", "Tab"):
                self.choice += -1 if key == "Up" else 1
            elif key == "Backspace":
                self._find(self.query[:-1])
            elif len(key) == 1 and key.isprintable():
                self._find((self.query + key)[:128])
            return True
        if self.editing is not None:
            if key not in ("Tab", "BackTab"):
                return self._edit(key)
            self._keep()
        if key in ("F1", "Ctrl+p"):
            self._find("")
            return True
        if self.focus:
            if self.controls[self.focus]["kind"] == "custom":
                if self._activate(self.focus, key):
                    return True
            elif self.explicit_focus and key in ("Enter", " "):
                return self._activate(self.focus, key)
        target = self.options.keys.get(key)
        if target is None:
            target = next(
                (
                    k
                    for k, n in self.controls.items()
                    if any(s.casefold() == key.casefold() for s in n["shortcuts"])
                ),
                None,
            )
        if target in self.controls:
            if target == self.focus and self.controls[target]["kind"] == "custom":
                return None
            handled = self._activate(target, key)
            if handled:
                self.explicit_focus = False
            return handled
        if (
            self.focus
            and key in ("Enter", " ")
            and self.controls[self.focus]["kind"] != "custom"
        ):
            return self._activate(self.focus, key)
        if key in ("PageUp", "PageDown"):
            self.top += (-1 if key == "PageUp" else 1) * max(1, self.height - 3)
            self.follow = False
            return True
        if self.options.vim:
            key = {"h": "Left", "j": "Down", "k": "Up", "l": "Right"}.get(key, key)
        keys = list(self.controls)
        if (
            key in ("Tab", "BackTab", "Left", "Right", "Up", "Down", "Home", "End")
            and keys
        ):
            i = keys.index(self.focus)
            if embedded and (
                (key == "Tab" and i == len(keys) - 1) or (key == "BackTab" and i == 0)
            ):
                return None
            self.notice = ""
            self.explicit_focus = True
            step = -1 if key in ("BackTab", "Left", "Up") else 1
            if key in ("Up", "Down") and self.focus in self.positions:
                x, y = self.positions[self.focus]
                candidates = [
                    k for k, (cx, cy) in self.positions.items() if (cy - y) * step > 0
                ]
                if candidates:
                    self.focus = min(
                        candidates,
                        key=lambda k: (
                            abs(self.positions[k][1] - y),
                            abs(self.positions[k][0] - x),
                        ),
                    )
                else:
                    self.focus = keys[(i + step) % len(keys)]
            else:
                self.focus = keys[
                    0
                    if key == "Home"
                    else -1
                    if key == "End"
                    else (i + step) % len(keys)
                ]
            self.follow = True
            return True
        if key in ("q", "Escape"):
            return False
        return None

    def click(self, x, y):
        for left, row, size, key, event in reversed(self.hits):
            if row == y and left <= x < left + size:
                self.notice = ""
                if self.query is not None:
                    if self.picker and key is True:
                        # The approval can appear under a pointer that is still
                        # double-clicking. Select it first, then click again.
                        matches = self.matches()
                        index = matches.index(key)
                        early = time.monotonic() - self.opened < 0.5
                        if early or self.choice % len(matches) != index:
                            self.choice = index
                            return
                    self._choose(key)
                    return
                self._keep()
                self.explicit_focus = True
                if event is None:
                    self.focus = key
                    self.follow = True
                else:
                    self._activate(key, event)
                return

    def _caret(self, width):
        """Keep the insertion point visible and distinct without color."""
        text = self.text.replace("\n", "↵").replace("\t", "→")
        before = list(clusters(text[: self.pos]))
        room = width - 1
        start = len(before)
        while start:
            room -= clip(before[start - 1], 4, self.ascii_only)[1]
            if room < 0:
                break
            start -= 1
        return "".join(before[start:]) + "│" + text[self.pos :]

    def _form_layout(self, form, x, y, w):
        draft = self.drafts[form]
        start = y

        def write(text, tone="normal", key=None):
            nonlocal y
            if key:
                self.positions[key] = (x + w // 2, y)
                self.regions.append((x, y, w, key, "Enter"))
            text, size = clip(text, w, self.ascii_only)
            self.lines.append(Span(x, y, text + " " * (w - size), tone))
            y += 1

        def prose(text, tone="normal"):
            for line in fold(text, w, self.ascii_only):
                write(line, tone)

        write(draft.form["title"], "strong")
        if draft.form["description"]:
            prose(draft.form["description"], "muted")
        for name, kind, label, item in self._parts(draft):
            key = (form, name, kind)
            focused = key == self.focus
            mark = "> " if focused else "  "
            tone = "focus" if focused else "normal"
            if kind == "submit":
                text = ">" + label + "<" if focused else "[" + label + "]"
                write(text, "focus" if focused else "button", key)
            elif kind == "null":
                checked = "[x] " if draft.null(item) else "[ ] "
                write(mark + checked + label, tone, key)
            else:
                if unit := item.get("duration_unit"):
                    label += f" ({unit})"
                # A long label must not push the value off a small screen.
                label, size = clip(
                    mark + label, min(max(8, w // 2), max(1, w - 6)), self.ascii_only
                )
                if key == self.editing:
                    shown = self._caret(w - size - 2)
                else:
                    shown = draft.shown(item)
                write(label + ": " + shown, tone, key)
                if item["hint"]:
                    prose(item["hint"], "muted")
                if error := draft.errors.get(name):
                    prose("! " + error, "strong")
        if draft.message:
            prose(draft.message, "accent")
        return y - start

    def _layout(self, node, x, y, w):
        kind, key, props = node["kind"], node["key"], node["props"]
        if kind == "form":
            return self._form_layout(key, x, y, w)
        children = node["children"]
        if kind in ("row", "column", "grid"):
            cols = self.options.columns.get(
                key, props.get("columns", len(children) if kind == "row" else 1)
            )
            cols = max(1, min(cols, max(1, w // (14 if kind == "row" else 6))))
            start = y
            for i in range(0, len(children), cols):
                row = children[i : i + cols]
                total = (
                    sum(c["style"].get("flex", 1) for c in row)
                    if kind == "row"
                    else cols
                )
                used = 0
                height = 0
                for child in row:
                    left = (w + 1) * used // total
                    used += child["style"].get("flex", 1) if kind == "row" else 1
                    size = (w + 1) * used // total - left - 1
                    height = max(height, self._layout(child, x + left, y, max(1, size)))
                y += height
            return y - start
        focused = key is not None and key == self.focus
        if key in self.controls:
            self.positions[key] = (x + w // 2, y)
        widget = self.widgets.get((key, props.get("name")))
        if widget:
            values = props["values"]
            h = max(1, min(500, widget.measure(w, dict(values))))
            canvas = Canvas(w, h, self.ascii_only)
            widget.paint(canvas, dict(values), focused, self.now)
            self.lines.extend(
                Span(x + s.x, y + s.y, s.text, s.tone) for s in canvas.spans
            )
            if key in self.controls:
                self.regions.extend((x, y + j, w, key, None) for j in range(h))
                self.regions.extend(
                    (x + a, y + b, size, key, event)
                    for a, b, size, event in canvas.targets
                )
        else:
            label = node["label"]
            tone = "strong" if node["style"].get("bold") else "normal"
            align = node["style"].get("align", "center")
            h = 1
            if kind == "clock":
                if "elapsed" in props:
                    elapsed = props["elapsed"] + int(self.now - self.started)
                    label = f"{elapsed // 3600:02}:{elapsed // 60 % 60:02}:{elapsed % 60:02}"
                else:
                    label = time.strftime("%H:%M:%S")
                tone = "accent"
            elif kind == "checkbox":
                tone = "focus" if focused else "normal" if node["enabled"] else "muted"
                align = "start"  # Checks line up, as in the graphical clients.
                left, right = "[]" if node["enabled"] else "()"
                mark = "x" if props["checked"] else " "
                label = f"{'>' if focused else ' '} {left}{mark}{right} {label}"
                if key in self.controls:
                    self.regions.append((x, y, w, key, "Enter"))
            elif kind == "button":
                tone = "focus" if focused else "button" if node["enabled"] else "muted"
                if key in self.controls:
                    self.regions.append((x, y, w, key, "Enter"))
                label = (
                    (">" + label + "<")
                    if focused
                    else "[" + label + "]"
                    if node["enabled"]
                    else "(" + label + ")"
                )
                h = 2 if self.spacious else 1
            elif key in self.options.results:
                label = self.options.results[key](label)
            text, size = clip(label, w, self.ascii_only)
            left = {"start": 0, "center": (w - size) // 2, "end": w - size}[align]
            self.lines.append(
                Span(x, y, " " * left + text + " " * (w - size - left), tone)
            )
        for child in children:
            h += self._layout(child, x, y + h, w)
        return h

    def frame(self, width, height):
        self.hits = []
        self.height = height
        canvas = Canvas(width, height, self.ascii_only)
        self.too_small = height < 4 or width < 10
        if not self.root or self.too_small:
            for y, line in enumerate(
                fold(self.error or "Resize", max(1, width), self.ascii_only)
            ):
                canvas.write(0, y, line)
            return canvas.spans
        self.now = time.monotonic()
        self.positions = {}
        self.lines = []
        self.regions = []
        self.spacious = height >= 16 and not self.options.compact
        edge = int(self.options.border)
        w = width - 2 * edge
        if self.query is not None:
            title, choices, _ = self.picker or ("", (), None)
            heading = fold(title, width, self.ascii_only)
            if self.picker is None:
                heading = ["Find > " + self.query]
            elif len(heading) > height - 3:
                # Never offer a choice whose full question cannot be read.
                self.too_small = True
                canvas.write(0, 0, "Resize")
                return canvas.spans
            for y, line in enumerate(heading):
                canvas.write(0, y, line, "accent")
            head = len(heading)
            if self.picker and self.query:
                canvas.write(0, head, "Filter > " + self.query, "accent")
                head += 1
            space = height - head - 1
            labels = dict(choices)
            keys = self.matches()
            index = self.choice % max(1, len(keys))
            offset = max(0, index - space + 1)
            for j, k in enumerate(keys[offset : offset + space]):
                node = self.controls.get(k) if self.picker is None else None
                canvas.write(
                    0,
                    j + head,
                    ("> " if k == keys[index] else "  ")
                    + (
                        node["label"] + "   " + " ".join(node["shortcuts"])
                        if node
                        else labels[k]
                    ),
                    "focus" if k == keys[index] else "normal",
                )
                self.hits.append((0, j + head, width, k, None))
            canvas.write(
                0,
                height - 1,
                ("Enter choose" if self.picker else "Enter jump")
                + "   Esc back   Tab next",
                "accent",
            )
            return canvas.spans
        notice = fold(self.notice, width, self.ascii_only)[: max(1, height // 4)]
        bottom = height - len(notice)
        space = bottom - 1
        total = self._layout(self.root["tree"], edge, 0, w)
        if self.follow and self.focus:
            row = self.positions[self.focus][1]
            self.top = min(row, max(self.top, row - space + 1))
        self.top = max(0, min(self.top, total - space))
        dy = 1 - self.top
        if edge:
            for row in range(1, bottom):
                canvas.write(0, row, "│", "muted")
                canvas.write(width - 1, row, "│", "muted")
        title = " " + self.options.title + " "
        if total > space:
            title += f" {self.top + 1}-{self.top + space}/{total} "
        canvas.write(0, 0, title + "─" * width, "accent")
        for s in self.lines:
            if 1 <= s.y + dy < bottom:
                canvas.write(s.x, s.y + dy, s.text, s.tone)
        self.lines.clear()
        self.hits = [
            (x, y + dy, size, k, event)
            for x, y, size, k, event in self.regions
            if 1 <= y + dy < bottom
        ]
        hint = " ".join(
            [
                *self.controls.get(self.focus, {}).get("shortcuts", []),
                *(k for k, v in self.options.keys.items() if v == self.focus),
            ]
        )
        if self.notice:
            for y, line in enumerate(notice, bottom):
                canvas.write(0, y, line, "accent")
        elif self.editing is not None:
            canvas.write(0, bottom, " Enter Keep  Esc Undo  F4 New line", "accent")
        else:
            canvas.write(0, bottom, " F1 Find  Tab Move  q Quit  " + hint, "accent")
        return canvas.spans
