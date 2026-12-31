"""Cell layout and interaction. No tty ownership or implicit application calls."""

from __future__ import annotations

import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Protocol

from ._ui import _check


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


def clip(text, limit, ascii_only=False):
    if isinstance(text, str) and text.isascii() and text.isprintable():
        return text[:limit], min(limit, len(text))
    result = []
    used = 0
    for part in clusters(text):
        if ascii_only and not part.isascii():
            part = {"÷": "/", "×": "*", "−": "-", "±": "+/-", "│": "|", "─": "-"}.get(
                part, "?"
            )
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
            or root.get("version") != 1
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
                else "Outcome unknown. Check before reopening."
            )
            self.close()
            return
        self.root = root
        self.started = time.monotonic()
        self.follow = True
        self.interval = None
        live = set()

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
            elif node["kind"] == "button" and node["enabled"]:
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
        if self.focus not in self.controls:
            self.explicit_focus = False
            self.focus = next(iter(self.controls), None)

    def close(self):
        root, self.root = self.root, None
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
        if node["kind"] == "custom":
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
        self.notice = ""
        message = {
            "action": "change",
            "id": key,
            "payload": payload,
            "session": self.root["session"],
            "revision": self.root["revision"],
        }
        self._accept(self.session.respond(message))
        return True

    def matches(self):
        return [
            key
            for key, node in self.controls.items()
            if fuzzy(
                self.query or "", node["label"] + " " + " ".join(node["shortcuts"])
            )
        ]

    def key(self, key, *, embedded=False):
        """True consumes a key, None bubbles to the host, False requests exit."""
        if self.too_small:
            return False if key in ("q", "Escape") else None
        if not self.root:
            return False
        if self.query is not None:
            matches = self.matches()
            if key == "Escape":
                self.query = None
            elif key == "Enter" and matches:
                self.explicit_focus = True
                self.focus = matches[self.choice % len(matches)]
                self.follow = True
                self.query = None
            elif key in ("Up", "Down", "Tab"):
                self.choice += -1 if key == "Up" else 1
            elif key == "Backspace":
                self.query = self.query[:-1]
                self.choice = 0
            elif len(key) == 1 and key.isprintable():
                self.query = (self.query + key)[:128]
                self.choice = 0
            return True
        if key in ("F1", "Ctrl+p"):
            self.query = ""
            self.choice = 0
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
            and self.controls[self.focus]["kind"] == "button"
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
                self.explicit_focus = True
                if self.query is not None:
                    self.focus = key
                    self.query = None
                    self.follow = True
                elif event is None:
                    self.focus = key
                    self.follow = True
                else:
                    self._activate(key, event)
                return

    def _layout(self, node, x, y, w):
        kind, key, props = node["kind"], node["key"], node["props"]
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
            canvas.write(0, 0, self.error or "Resize")
            return canvas.spans
        self.now = time.monotonic()
        self.positions = {}
        self.lines = []
        self.regions = []
        self.spacious = height >= 16 and not self.options.compact
        edge = int(self.options.border)
        w = width - 2 * edge
        space = height - 2
        if self.query is not None:
            canvas.write(0, 0, "Find > " + self.query, "accent")
            keys = self.matches()
            index = self.choice % max(1, len(keys))
            offset = max(0, index - space + 1)
            for j, k in enumerate(keys[offset : offset + space]):
                node = self.controls[k]
                canvas.write(
                    0,
                    j + 1,
                    ("> " if k == keys[index] else "  ")
                    + node["label"]
                    + "   "
                    + " ".join(node["shortcuts"]),
                    "focus" if k == keys[index] else "normal",
                )
                self.hits.append((0, j + 1, width, k, None))
            canvas.write(0, height - 1, "Enter jump   Esc back   Tab next", "accent")
            return canvas.spans
        total = self._layout(self.root["tree"], edge, 0, w)
        if self.follow and self.focus:
            row = self.positions[self.focus][1]
            self.top = min(row, max(self.top, row - space + 1))
        self.top = max(0, min(self.top, total - space))
        dy = 1 - self.top
        if edge:
            for row in range(1, height - 1):
                canvas.write(0, row, "│", "muted")
                canvas.write(width - 1, row, "│", "muted")
        title = " " + self.options.title + " "
        if total > space:
            title += f" {self.top + 1}-{self.top + space}/{total} "
        canvas.write(0, 0, title + "─" * width, "accent")
        for s in self.lines:
            if 1 <= s.y + dy < height - 1:
                canvas.write(s.x, s.y + dy, s.text, s.tone)
        self.lines.clear()
        self.hits = [
            (x, y + dy, size, k, event)
            for x, y, size, k, event in self.regions
            if 1 <= y + dy < height - 1
        ]
        hint = " ".join(
            [
                *self.controls.get(self.focus, {}).get("shortcuts", []),
                *(k for k, v in self.options.keys.items() if v == self.focus),
            ]
        )
        canvas.write(
            0,
            height - 1,
            self.notice or " F1 Find  Tab Move  q Quit  " + hint,
            "accent",
        )
        return canvas.spans
