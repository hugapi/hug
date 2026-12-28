"""Keyboard and mouse local host for hug application sessions."""

import argparse
import curses
import os
import sys
import textwrap
import time
import unicodedata
from functools import partial


def clean(value):
    return "".join(c if c.isprintable() else " " for c in str(value))


def width(text):
    return sum(
        0 if unicodedata.combining(c) else 1 + (unicodedata.east_asian_width(c) in "WF")
        for c in text
    )


def fit(text, cells):
    """Clip in terminal cells, including full-width characters."""
    text = clean(text)
    if width(text) <= cells:
        return text
    end = 0
    for i, ch in enumerate(text):
        end += width(ch)
        if end >= cells:
            return text[:i] + "…"
    return text


def mouse():
    try:
        _, x, y, _, state = curses.getmouse()
    except curses.error:
        return None
    if state & curses.BUTTON4_PRESSED:
        return "up", x, y
    if state & getattr(curses, "BUTTON5_PRESSED", 0):
        return "down", x, y
    if state & curses.BUTTON1_PRESSED:
        return "click", x, y
    return None


class Screen:
    """A keyboard and mouse host. Only the current frame owns click targets."""

    def __init__(self, window):
        self.window = window
        self.index = self.top = 0
        self.message = ""
        self.rows = []
        self.hits = []
        self.stopped = False
        self.colors = [
            0,
            curses.A_BOLD,
            curses.A_BOLD,
            curses.A_REVERSE,
            curses.A_REVERSE,
            curses.A_BOLD,
            curses.A_UNDERLINE,
        ]
        if curses.has_colors():
            curses.start_color()
            palette = (
                [(255, 25), (117, 17), (17, 117), (255, 24), (153, 17), (231, 32)]
                if curses.COLORS >= 256
                else [(7, 4), (6, 0), (0, 6), (7, 4), (7, 0), (7, 4)]
            )
            for i, pair in enumerate(palette, 1):
                curses.init_pair(i, *pair)
                self.colors[i] = curses.color_pair(i) | (curses.A_BOLD if i != 5 else 0)
        self.window.keypad(True)
        curses.set_escdelay(40)
        try:
            curses.mouseinterval(0)
            curses.mousemask(
                curses.BUTTON1_PRESSED
                | curses.BUTTON4_PRESSED
                | getattr(curses, "BUTTON5_PRESSED", 0)
            )
        except curses.error:
            pass

    def line(self, text, action=None, color=0):
        self.rows.append((clean(text), action, color))

    def paragraph(self, text):
        for part in str(text).splitlines():
            for line in textwrap.wrap(clean(part), max(12, self.cols - 9)):
                self.line(line)

    def heading(self, text):
        if self.rows:
            self.line("")
        self.line(text, color=2)

    def button(self, text, action, *args):
        self.line(text, partial(action, *args), 4)

    def put(self, y, x, text, color=0, cells=None):
        available = self.cols - x - 1
        if not 0 <= y < self.height or available <= 0 or x < 0:
            return
        cells = min(cells, available) if cells is not None else available
        if cells <= 0:
            return
        text = fit(text, cells)
        try:
            self.window.addstr(
                y, x, text + " " * (cells - width(text)), self.colors[color]
            )
        except curses.error:
            pass

    def target(self, y, x, cells, action):
        self.hits.append((y, x, x + cells, action))

    def select(self, index):
        self.index = index
        action = self.rows[index][1]
        if action:
            self.message = ""
            action()

    def stop(self):
        self.stopped = True

    def tabs(self, labels, active, change):
        """Register tab labels and their zero-based destination for this frame."""
        self.labels = list(map(clean, labels))
        self.active = active
        self.change = change

    def switch(self, index):
        if index != self.active:
            self.change(index)

    def draw_tabs(self):
        if not self.labels:
            return 1
        span = self.cols - 3
        count = min(len(self.labels), max(1, span // 14))
        if count < len(self.labels) <= 2 * count:
            count = (len(self.labels) + 1) // 2
        # Wrap short bars. For large menus page to the active group.
        if len(self.labels) > count * 2:
            first = max(0, self.active) // count * count
            indices = range(first, min(first + count, len(self.labels)))
        else:
            indices = range(len(self.labels))
        for j, i in enumerate(indices):
            y = 1 + j // count
            x = 1 + (j % count) * span // count
            size = 1 + ((j % count) + 1) * span // count - x - 1
            prefix = f"{i + 1} " if i < 9 else ""
            text = fit(prefix + self.labels[i], size)
            self.put(
                y,
                x,
                " " * ((size - width(text)) // 2) + text,
                3 if i == self.active else 5,
                size,
            )
            self.target(y, x, size, partial(self.switch, i))
        return 2 + (len(indices) - 1) // count

    def draw(self, app):
        self.window.erase()
        self.hits = []
        self.put(0, 0, "  hug   /   " + app.title, 1)
        y = self.draw_tabs()
        if self.height < 8 or self.height - y < 5 or self.cols < 26:
            self.hits = []
            self.put(0, 0, "Resize terminal", 1)
            self.window.refresh()
            return False
        size = self.height - y - 2
        self.index = max(0, min(self.index, len(self.rows) - 1))
        self.top = max(0, min(self.top, self.index, max(0, len(self.rows) - size)))
        self.top = max(self.top, self.index - size + 1)
        for i, (text, action, color) in enumerate(
            self.rows[self.top : self.top + size], self.top
        ):
            row = y + i - self.top
            selected = i == self.index
            if action:
                self.put(
                    row,
                    2,
                    (" ▸ " if selected else "   ") + text,
                    3 if selected else color or 5,
                    self.cols - 7,
                )
                self.put(row, self.cols - 5, " › ", 3 if selected else color or 5, 3)
                self.target(row, 2, self.cols - 4, partial(self.select, i))
            elif color == 2:
                self.put(
                    row,
                    1,
                    " " + text + "  " + "─" * max(0, self.cols - width(text) - 7),
                    2,
                    self.cols - 3,
                )
            else:
                self.put(row, 2, "  " + text, 0, self.cols - 5)
        if len(self.rows) > size:
            thumb = self.top * (size - 1) // (len(self.rows) - size)
            for step in range(size):
                self.put(y + step, self.cols - 2, "█" if step == thumb else "│", 2, 1)
                self.target(
                    y + step, self.cols - 2, 1, partial(self.scroll, step - thumb)
                )
        self.put(
            self.height - 2,
            0,
            " " + (self.message or "Tab to move   Enter to select   ↑↓ scroll"),
            5,
        )
        x = 0
        commands = [("q", "Quit", self.stop), ("F1", "Help", self.help)]
        if getattr(app, "refreshable", True):
            commands.append(("F5", "Refresh", partial(app.key, self, curses.KEY_F5)))
        if self.labels:
            commands.extend(
                [
                    ("←", "Prev", partial(self.relative, -1)),
                    ("→", "Next", partial(self.relative, 1)),
                ]
            )
        for key, label, action in commands:
            text = f" {key} {label} "
            if x + width(text) >= self.cols:
                break
            self.put(self.height - 1, x, text, 1, width(text))
            self.target(self.height - 1, x, width(text), action)
            x += width(text) + 1
        self.window.refresh()
        return True

    def relative(self, step):
        if self.labels:
            self.switch(
                (self.active + step) % len(self.labels)
                if self.active >= 0
                else (0 if step > 0 else len(self.labels) - 1)
            )

    def scroll(self, step):
        self.index = max(0, min(self.index + step, len(self.rows) - 1))
        self.top = max(0, self.top + step)

    def click(self, event):
        if not event:
            return
        kind, x, y = event
        if kind != "click":
            self.scroll(3 if kind == "down" else -3)
            return
        for row, left, right, action in self.hits:
            if row == y and left <= x < right:
                action()
                return

    def help(self):
        self.dialog(
            "Keyboard & mouse",
            [
                "Click a tab or use ← → and 1–9",
                "Tab / Shift+Tab   Move between controls",
                "Enter or click     Open a control",
                "Wheel / PgUp / PgDn   Scroll",
                "Edit: Ctrl+U clears, Esc cancels",
                "F5 refresh   q quit",
            ],
            "Close",
            info=True,
        )

    def confirm(self, label):
        return self.dialog("Confirm action", [label], "Confirm")

    def ask(self, label, value="", *, secret=False, limit=4096):
        return self.dialog(
            label, [], "OK", value=str(value), secret=secret, limit=limit
        )

    def dialog(
        self, title, lines, accept, *, value=None, secret=False, limit=4096, info=False
    ):
        """Modal input owns the pointer until accepted or cancelled."""
        answer = ""
        pos = len(value or "")
        self.window.timeout(-1)
        while True:
            self.height, self.cols = self.window.getmaxyx()
            w = min(64, self.cols - 4)
            if w < 22 or self.height < 8:
                return None
            body = [
                chunk for line in lines for chunk in textwrap.wrap(clean(line), w - 4)
            ]
            if value is not None:
                body = ["", ""]
            elif not info:
                body.append("Type yes ↵    " + answer)
            h = len(body) + 5
            if h > self.height:
                self.message = "Enlarge the terminal to view the full dialog."
                return None
            x = (self.cols - w) // 2
            y = (self.height - h) // 2
            for row in range(y, y + h):
                self.put(row, x, "", 5, w)
            self.put(y, x, " " + title, 1, w)
            for i, line in enumerate(body):
                self.put(y + 2 + i, x + 2, line, 5, w - 4)
            buttons = []
            for word, offset, ok in [(accept, 2, True), ("Cancel", w - 10, False)]:
                if info and not ok:
                    continue
                size = len(word) + 2
                self.put(y + h - 2, x + offset, " " + word + " ", 6 if ok else 4, size)
                buttons.append((x + offset, x + offset + size, ok))
            if value is not None:
                shown = "*" * len(value) if secret else clean(value)
                start = pos
                used = 0
                while start and used + width(shown[start - 1]) < w - 5:
                    start -= 1
                    used += width(shown[start])
                self.put(y + 2, x + 2, shown[start:], 3, w - 4)
                self.window.move(y + 2, x + 2 + used)
                curses.curs_set(1)
            self.window.refresh()
            try:
                c = self.window.get_wch()
            finally:
                curses.curs_set(0)
            if c == curses.KEY_RESIZE:
                self.window.erase()
                continue
            if c == curses.KEY_MOUSE:
                event = mouse()
                if not event or event[0] != "click":
                    continue
                _, mx, my = event
                if my == y + h - 2:
                    for left, right, ok in buttons:
                        if left <= mx < right:
                            return (True if value is None else value) if ok else None
                if value is not None and my == y + 2 and x + 2 <= mx < x + w - 2:
                    pos = start
                    while (
                        pos < len(shown) and width(shown[start : pos + 1]) <= mx - x - 2
                    ):
                        pos += 1
                continue
            if c == "\x1b":
                return None
            if value is None:
                if info:
                    return True
                if c in ("\n", "\r", curses.KEY_ENTER):
                    return answer == "yes"
                if c in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                    answer = answer[:-1]
                elif c == "\x15":
                    answer = ""
                elif isinstance(c, str) and c.isprintable():
                    answer = (answer + c.lower())[:4]
                continue
            if c in ("\n", "\r", curses.KEY_ENTER):
                return value
            if c in (curses.KEY_BACKSPACE, "\b", "\x7f") and pos:
                value = value[: pos - 1] + value[pos:]
                pos -= 1
            elif c == curses.KEY_DC:
                value = value[:pos] + value[pos + 1 :]
            elif c == "\x15":
                value = ""
                pos = 0
            elif c in (curses.KEY_HOME, "\x01"):
                pos = 0
            elif c in (curses.KEY_END, "\x05"):
                pos = len(value)
            elif c == curses.KEY_LEFT:
                pos = max(0, pos - 1)
            elif c == curses.KEY_RIGHT:
                pos = min(len(value), pos + 1)
            elif isinstance(c, str) and c.isprintable() and len(value) < limit:
                value = value[:pos] + c + value[pos:]
                pos += 1

    def step(self, direction):
        for n in range(1, len(self.rows) + 1):
            i = (self.index + direction * n) % len(self.rows)
            if self.rows[i][1]:
                self.index = i
                break

    def loop(self, app):
        curses.curs_set(0)
        while not self.stopped:
            self.height, self.cols = self.window.getmaxyx()
            self.rows = []
            self.labels = []
            app.render(self)
            ready = self.draw(app)
            self.window.timeout(1000)
            try:
                c = self.window.get_wch()
            except curses.error:
                app.tick(self)
                continue
            if c in ("q", "\x1b"):
                return 0
            if not ready:
                if c == curses.KEY_MOUSE:
                    mouse()
                continue
            if c == curses.KEY_MOUSE:
                self.click(mouse())
            elif c in ("\n", "\r", curses.KEY_ENTER, " ") and self.rows:
                if self.rows[self.index][1]:
                    self.select(self.index)
                else:
                    self.step(1)
            elif c in ("\t", curses.KEY_BTAB):
                self.step(1 if c == "\t" else -1)
            elif c in (curses.KEY_DOWN, "j", curses.KEY_UP, "k"):
                self.index += 1 if c in (curses.KEY_DOWN, "j") else -1
            elif c in (curses.KEY_NPAGE, curses.KEY_PPAGE):
                self.scroll((self.height - 5) * (1 if c == curses.KEY_NPAGE else -1))
            elif c in (curses.KEY_HOME, curses.KEY_END):
                self.index = 0 if c == curses.KEY_HOME else len(self.rows) - 1
            elif c in (curses.KEY_LEFT, curses.KEY_RIGHT):
                self.relative(1 if c == curses.KEY_RIGHT else -1)
            elif isinstance(c, str) and c in "123456789" and int(c) <= len(self.labels):
                self.switch(int(c) - 1)
            elif c in (curses.KEY_F1, "?"):
                self.help()
            else:
                app.key(self, c)
        return 0


def flatten(node):
    if node["kind"] == "tool":
        yield from flatten(node["control"])
    elif node.get("children") is not None:
        for child in node["children"]:
            yield from flatten(child)
    else:
        yield node


class Application:
    title = "Terminal"

    def __init__(self, session):
        self.session = session
        self.drafts = {}
        self.results = {}
        self.open(session.respond({"action": "open"}))

    def request(self, action, **params):
        if self.nav:
            params["view"] = self.nav["view"]
        return self.session.respond({"action": action, **params})

    def open(self, data):
        self.nav = data.get("navigation", {})
        self.project = data.get("project")
        self.nodes = list(flatten(data["root"])) if "root" in data else []
        self.filters = {}
        self.tables = {}
        self.title = next(
            (
                m["text"]
                for m in self.nav.get("menu", [])
                if m.get("path") and m["path"] == self.nav.get("route")
            ),
            self.nav.get("route") or "Terminal",
        )
        self.notice = data.get("error", "")
        if data.get("sign_in"):
            self.notice = "Protected page. Open with hug ui --sign-in."
        for node in self.nodes:
            if node["kind"] == "table":
                self.read(node)

    def read(self, node, page=None):
        args = {"id": node["id"]}
        if node.get("filters"):
            args["filters"] = self.filters.setdefault(
                node["id"], {f["name"]: f["default"] for f in node["filters"]}
            )
        if page:
            args["page"] = page
        reply = self.request("read", **args)
        self.tables[node["id"]] = (reply, time.monotonic())

    def tick(self, screen):
        for node in self.nodes:
            if node["kind"] == "table" and node.get("every"):
                reply, last = self.tables[node["id"]]
                if not reply.get("error") and time.monotonic() - last >= node["every"]:
                    self.read(node)

    def key(self, screen, key):
        if key == curses.KEY_F5:
            for node in self.nodes:
                if node["kind"] == "table":
                    self.read(node)

    def go(self, screen, action, **kwargs):
        data = self.request(action, **kwargs)
        if "root" in data or "project" in data:
            self.open(data)
            screen.index = screen.top = 0
        else:
            screen.message = data.get("error", "Cannot open selection.")

    def picker(self, s, p):
        s.heading(p.get("module") or "Project")
        s.line("Review local sources before importing.")
        if p.get("module") and p["module"] != p.get("scope", ""):
            s.button(
                "Up",
                partial(self.go, s, "browse", module=p["module"].rpartition(".")[0]),
            )
        for item in p["modules"]:
            name = item["name"]
            s.button(name, partial(self.go, s, "browse", module=name))
        for item in p["callables"]:
            s.line(item["name"] + str(item.get("signature") or ""))
        if p.get("review"):

            def approve():
                if s.confirm("Trust and open " + p["file"] + "?"):
                    self.go(s, "activate", review=p["review"], trusted=True)

            s.paragraph("Imports: " + ", ".join([*p["initializers"], p["file"]]))
            s.button("Trust and open " + p["file"], approve)
        elif not p["modules"]:
            s.line("No runnable module here. Check the target and access rules.")

    def edit(self, s, field, values):
        name = field["name"]
        value = values.get(name, field.get("default"))
        if field["kind"] == "bool":
            value = str(value).lower() != "true"
        elif field.get("choices"):
            options = list(map(str, field["choices"]))
            value = (
                options[(options.index(str(value)) + 1) % len(options)]
                if str(value) in options
                else options[0]
            )
        else:
            value = s.ask(field["label"], "" if value is None else value)
            if value is None:
                return
        values[name] = value
        if not field.get("choices"):
            s.step(1)

    def submit(self, s, form, key, values):
        if (form.get("destructive") or form.get("confirmation")) and not s.confirm(
            form.get("confirmation") or "Continue?"
        ):
            return
        reply = self.request("submit", id=form["id"], values=dict(values))
        self.results[key] = reply
        if "result" not in reply:
            s.message = reply.get("error", "Check the outcome before retrying.")
            return
        s.message = "Completed · " + form["title"]
        for name in form.get("clear_on_success") or ():
            values.pop(name, None)
        for node in self.nodes:
            if node["kind"] != "table":
                continue
            if form["id"] in (node.get("refresh") or "").split():
                self.read(node)
                if self.tables[node["id"]][0].get("error"):
                    s.message = "Saved. Read failed. F5 retries the read only."
            elif form["id"] == node.get("invalidate"):
                self.tables[node["id"]] = (
                    {"error": "Out of date. Refresh to read."},
                    0,
                )
        if reply.get("next_page"):
            self.go(s, "navigate", path=reply["next_page"])

    def form(self, s, node):
        key = (self.nav.get("route"), node["id"])
        values = self.drafts.setdefault(key, {})
        reply = self.results.get(key, {})
        s.heading(node["title"])
        if node.get("description"):
            s.paragraph(node["description"])
        for f in node["fields"]:
            if (
                f.get("reference")
                or f.get("available_if")
                or f["kind"] in ("file", "strings", "records")
            ):
                s.line("Use hug ui for " + f["label"] + ".")
                return
        for f in node["fields"]:
            name = f["name"]
            value = values.get(name, f.get("default"))
            if f["kind"] == "bool":
                value = "[x]" if str(value).lower() == "true" else "[ ]"
            elif value is None:
                value = (
                    "choose"
                    if f.get("choices")
                    else "required"
                    if f.get("required")
                    else "optional"
                )
            s.line(f"{f['label']}   ‹ {value} ›", partial(self.edit, s, f, values))
            if f.get("hint"):
                s.paragraph(f["hint"])
            if error := reply.get("errors", {}).get(name):
                s.paragraph(error)
        s.button(node["button"], self.submit, s, node, key, values)
        if reply.get("error"):
            s.paragraph(reply["error"])
        if "result" in reply:
            s.paragraph(str(reply["result"]))
        if records := reply.get("records"):
            self.rows(s, records["columns"], records["rows"])

    def filter_table(self, node, field):
        values = self.filters[node["id"]]
        choices = field["choices"]
        name = field["name"]
        values[name] = choices[(choices.index(values[name]) + 1) % len(choices)]
        self.read(node)

    def rows(self, s, columns, rows):
        if not rows:
            s.line("No entries on this page.")
        for row in rows:
            s.paragraph(
                "   ·   ".join(
                    f"{label}: {clean(cell)}" for label, cell in zip(columns, row)
                )
            )

    def render(self, s):
        if self.notice:
            s.paragraph(self.notice)
        if self.project is not None:
            self.picker(s, self.project)
            return
        if self.nav.get("back"):
            s.button("Back", self.go, s, "back")
        menu = [item for item in self.nav.get("menu", []) if item.get("path")]
        if menu:
            active = next(
                (
                    i
                    for i, item in enumerate(menu)
                    if item["path"] == self.nav.get("route")
                ),
                -1,
            )
            s.tabs(
                [item["text"] for item in menu],
                active,
                lambda i: self.go(s, "navigate", path=menu[i]["path"]),
            )
        for node in self.nodes:
            kind = node["kind"]
            if kind == "form":
                self.form(s, node)
            elif kind == "heading":
                s.heading(node["text"])
            elif kind == "link" and node.get("path"):
                s.button(
                    node["text"], partial(self.go, s, "navigate", path=node["path"])
                )
            elif kind == "table":
                s.heading(node["title"])
                for field in node.get("filters", ()):
                    value = self.filters[node["id"]][field["name"]]
                    s.button(
                        f"{field['label']} · {value}", self.filter_table, node, field
                    )
                reply, _ = self.tables[node["id"]]
                if reply.get("error"):
                    s.paragraph(reply["error"])
                else:
                    self.rows(s, node["columns"], reply["rows"])
                s.button("Refresh", self.read, node)
                if reply.get("next"):
                    s.button("Next page", self.read, node, reply["next"])
            elif node.get("text"):
                s.paragraph(node["text"])
            elif kind == "image":
                s.line(node.get("alt", "Image"))


def run(session):
    return curses.wrapper(lambda window: Screen(window).loop(Application(session)))


def main():
    from . import _worker

    _worker._handshake(sys.argv.pop(1))
    parser = argparse.ArgumentParser(prog="hug tui", allow_abbrev=False)
    parser.add_argument("--page")
    parser.add_argument("target", nargs="?", default=".")
    args = parser.parse_args()
    if (
        not sys.stdin.isatty()
        or not sys.stdout.isatty()
        or os.getenv("TERM") in (None, "dumb")
    ):
        parser.error("Open an interactive terminal before starting a trusted app.")
    if args.target.startswith("-") or (
        args.page is not None and not args.page.startswith("/")
    ):
        parser.error("Choose a local module or function and a fixed /page.")
    try:
        import hug_flutter
        from hug_flutter import runtime
    except ImportError:
        parser.error("Install the matching hug-flutter runtime for hug tui.")
    import inspect

    if (
        getattr(hug_flutter, "PROTOCOL_TAG", None)
        != _worker._VERSION + "+protocol." + str(_worker._PROTOCOL)
        or "terminal" not in inspect.signature(runtime.main).parameters
    ):
        parser.error("Update hug and hug-flutter together for terminal support.")
    os.umask(0o077)
    try:
        return runtime.main(terminal=run)
    except runtime.Unsupported as exc:
        parser.error(clean(exc))
    except KeyboardInterrupt:
        return 130
    except Exception:  # noqa: BLE001 - keep untrusted error details private
        parser.error(
            "Could not open this app. Check the target with hug inspect and verify terminal support."
        )


if __name__ == "__main__":
    sys.exit(main())
