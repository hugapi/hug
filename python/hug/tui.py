"""Keyboard-driven local host for hug application sessions."""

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


class Screen:
    """A scrollable list of text, editable inputs and explicit actions."""

    def __init__(self, window):
        self.window = window
        self.index = self.top = 0
        self.message = ""
        self.rows = []
        self.colors = [0, curses.A_BOLD, curses.A_BOLD, curses.A_REVERSE]
        if curses.has_colors():
            curses.start_color()
            blue = 33 if curses.COLORS >= 256 else curses.COLOR_BLUE
            for i, (fg, bg) in enumerate(
                [
                    (curses.COLOR_WHITE, blue),
                    (curses.COLOR_CYAN, curses.COLOR_BLACK),
                    (
                        curses.COLOR_BLACK,
                        117 if curses.COLORS >= 256 else curses.COLOR_CYAN,
                    ),
                ],
                1,
            ):
                curses.init_pair(i, fg, bg)
                self.colors[i] = curses.color_pair(i) | curses.A_BOLD
        self.window.keypad(True)
        curses.set_escdelay(40)

    def line(self, text, action=None, color=0):
        self.rows.append((clean(text), action, color))

    def paragraph(self, text):
        for part in str(text).splitlines():
            for line in textwrap.wrap(clean(part), max(16, self.cols - 6)):
                self.line(line)

    def heading(self, text):
        if self.rows:
            self.line("")
        self.line(text, color=2)

    def button(self, text, action, *args):
        self.line("[ " + str(text) + " ]", partial(action, *args))

    def put(self, y, text, color=0):
        if 0 <= y < self.height:
            try:
                self.window.addnstr(
                    y,
                    0,
                    clean(text),
                    max(0, self.cols - 1),
                    self.colors[color] if color else 0,
                )
            except curses.error:
                pass

    def draw(self, title, footer):
        self.window.erase()
        self.put(0, ("  hug   /   " + title).ljust(self.cols), 1)
        size = max(1, self.height - 4)
        self.index = max(0, min(self.index, len(self.rows) - 1))
        self.top = max(0, min(self.top, self.index, max(0, len(self.rows) - size)))
        self.top = max(self.top, self.index - size + 1)
        for i, (text, action, color) in enumerate(
            self.rows[self.top : self.top + size], self.top
        ):
            label = (" › " if action else "   ") + text
            self.put(
                1 + i - self.top,
                label.ljust(self.cols) if self.index == i else label,
                3 if self.index == i else color,
            )
        self.put(self.height - 2, " " + self.message, 2)
        self.put(self.height - 1, footer)
        self.window.refresh()

    def ask(self, label, value="", *, secret=False, limit=4096):
        value = str(value)
        pos = len(value)
        self.window.timeout(-1)
        while True:
            self.height, self.cols = self.window.getmaxyx()
            y = self.height - 3
            if y < 1 or self.cols < 16:
                return None
            self.window.move(y, 0)
            self.window.clrtobot()
            self.put(y, " " + label, 1)
            shown = "*" * len(value) if secret else clean(value)
            start = pos
            used = 0
            while start and used + width(shown[start - 1]) < self.cols - 5:
                start -= 1
                used += width(shown[start])
            self.put(y + 1, " > " + shown[start:])
            self.put(y + 2, " Enter accept   Esc cancel   Ctrl-U clear")
            self.window.move(y + 1, 3 + used)
            curses.curs_set(1)
            try:
                c = self.window.get_wch()
            finally:
                curses.curs_set(0)
            if c in ("\n", "\r", curses.KEY_ENTER):
                return value
            if c == "\x1b":
                return None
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

    def confirm(self, label):
        return self.ask(label + "  (type yes)") == "yes"

    def step(self, direction):
        for n in range(1, len(self.rows) + 1):
            i = (self.index + direction * n) % len(self.rows)
            if self.rows[i][1]:
                self.index = i
                break

    def loop(self, app):
        curses.curs_set(0)
        while True:
            self.height, self.cols = self.window.getmaxyx()
            self.rows = []
            app.render(self)
            self.draw(app.title, app.footer)
            self.window.timeout(1000)
            try:
                c = self.window.get_wch()
            except curses.error:
                app.tick(self)
                continue
            if c in ("q", "\x1b"):
                return 0
            if c in ("\n", "\r", curses.KEY_ENTER, " ") and self.rows:
                _, action, _ = self.rows[self.index]
                if action:
                    self.message = ""
                    action()
                else:
                    self.step(1)
            elif c in ("\t", curses.KEY_BTAB):
                self.step(1 if c == "\t" else -1)
            elif c in (curses.KEY_DOWN, "j", curses.KEY_UP, "k"):
                self.index += 1 if c in (curses.KEY_DOWN, "j") else -1
            elif c in (curses.KEY_NPAGE, curses.KEY_PPAGE):
                self.index += (self.height - 5) * (1 if c == curses.KEY_NPAGE else -1)
            elif c in (curses.KEY_HOME, curses.KEY_END):
                self.index = 0 if c == curses.KEY_HOME else len(self.rows) - 1
            else:
                app.key(self, c)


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
    footer = " Tab move   Enter edit/select   F5 refresh   q quit"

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
        self.title = self.nav.get("route") or "Terminal"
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
            screen.index = 0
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
        for node in self.nav.get("menu", []) + self.nodes:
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
