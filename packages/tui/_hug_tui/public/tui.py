"""Keyboard and mouse local host for hug application sessions."""

import argparse
import base64
import curses
import os
import stat
import sys
import textwrap
import time
import unicodedata
from contextlib import suppress
from decimal import Decimal, InvalidOperation
from functools import partial
from types import ModuleType

from ._terminal_view import Canvas as Canvas  # noqa: PLC0414
from ._terminal_view import Options as Options  # noqa: PLC0414
from ._terminal_view import View as View  # noqa: PLC0414
from ._terminal_view import Widget as Widget  # noqa: PLC0414
from ._terminal_view import configure as configure  # noqa: PLC0414
from ._terminal_view import form_inputs, shift, shift_line


class _TerminalModule(ModuleType):
    """Keep hug.tui.Application available alongside the registration decorator."""

    def __call__(self, name=None):
        try:
            from ._registry import tui
        except ModuleNotFoundError as error:
            if error.name != "hug._registry":
                raise
            raise ImportError(
                "@hug.tui() needs hug-dev. Install it with: pip install "
                '"hug[dev]". Use hug.tui.form or hug.tui.run here.',
                name="_hug_dev",
            ) from None
        return tui(name)


if __name__ == "hug.tui":
    sys.modules[__name__].__class__ = _TerminalModule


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


def _review_rows(lines, cells):
    """Wrap without shortening paths, collapsing whitespace or hiding controls."""
    for line in lines:
        row = ""
        used = 0
        for char in line:
            piece = char if char.isprintable() else ascii(char)[1:-1]
            size = width(piece)
            if used + size > cells:
                split = row.rfind(" ") + 1 or len(row)
                yield row[:split]
                row = row[split:]
                used = width(row)
                if used + size > cells:
                    yield row
                    row, used = "", 0
            row += piece
            used += size
        yield row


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
        self.back = False
        self.stopped = False
        self.typeahead = False
        self.colors = [
            0,
            curses.A_BOLD,
            curses.A_BOLD,
            curses.A_REVERSE,
            curses.A_REVERSE,
            curses.A_BOLD,
            curses.A_UNDERLINE,
        ]
        if (
            curses.has_colors()
            and "NO_COLOR" not in os.environ
            and not os.getenv("HUG_HIGH_CONTRAST")
        ):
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

    def theme(self, style):
        if (
            not curses.has_colors()
            or curses.COLORS < 256
            or "NO_COLOR" in os.environ
            or os.getenv("HUG_HIGH_CONTRAST")
        ):
            return
        accent = style.get("accent") or "#16599b"
        rgb = bytes.fromhex(accent.lstrip("#"))
        indices = [
            min(range(6), key=lambda n: abs((0, 95, 135, 175, 215, 255)[n] - v))
            for v in rgb
        ]
        r, g, b = indices
        color = 16 + 36 * r + 6 * g + b
        fg = 16 if sum(a * b for a, b in zip(rgb, (299, 587, 114))) > 140000 else 231
        curses.init_pair(7, fg, color)
        self.colors[1] = self.colors[4] = curses.color_pair(7) | (
            0 if style.get("emphasis") == "normal" else curses.A_BOLD
        )
        self.colors[0] = curses.A_BOLD if style.get("emphasis") == "bold" else 0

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
        self.shortcut(
            "F10" if self.typeahead else "q", "Back" if self.back else "Quit", self.stop
        )
        if not self.back and "/" not in self.shortcuts:
            self.shortcut("/", "Find", self.jump_to)
        if getattr(app, "refreshable", True):
            self.shortcut("F5", "Refresh", partial(app.key, self, curses.KEY_F5))
        if self.labels:
            self.shortcut("←", "Prev", partial(self.relative, -1))
            self.shortcut("→", "Next", partial(self.relative, 1))
        for keys, label, action in self.commands:
            text = f" {keys[0]} {label} "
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

    def shortcut(self, key, label, action, *aliases):
        for name in (key, *aliases):
            self.shortcuts[name] = action
        self.commands.append(((key, *aliases), label, action))

    def help(self):
        lines = [f"{' or '.join(keys)}   {label}" for keys, label, _ in self.commands]
        if self.labels:
            lines.append("Click a tab or use 1–9")
        if not self.back:
            lines.append("Ctrl+P   Find a control")
        if "Esc" not in self.shortcuts:
            lines.append("Esc   " + ("Back" if self.back else "Quit"))
        lines.extend(
            [
                "Tab / Shift+Tab   Move between controls",
                "Enter or click     Open a control",
                "↑ ↓ / Wheel / PgUp / PgDn   Scroll",
                "Edit: Ctrl+U clears, Esc cancels",
            ]
        )
        self.dialog("Keyboard & mouse", lines, "Close", info=True)

    def choose(self, title, items):
        return menu(self, title, items, wrap=True)

    def confirm(self, label, *, review=None):
        return self.dialog("Confirm action", [label], "Confirm", review=review)

    def confirm_library(self, label, *, review=None):
        """Return 'session', 'once' or None. Checking the box never runs code."""
        return self.dialog(
            "Trust installed code?", [label], "Confirm", remember=True, review=review
        )

    def _paged_confirmation(self, title, lines, remember):
        """Only a fresh typed decision on the final page can grant approval."""
        win = self.window
        size = None
        while True:
            current = win.getmaxyx()
            self.height, self.cols = current
            if current != size:
                size = current
                page, text = 0, ""
                rows = []
                if self.height >= 10 and self.cols >= 36:
                    rows = list(_review_rows(lines, self.cols - 2))
                    capacity = self.height - 5
                    pages = (len(rows) + capacity - 1) // capacity
                    # Balance the last page so the decision keeps context.
                    capacity = (len(rows) + pages - 1) // pages
            win.erase()
            if not rows:
                self.put(0, 0, "Resize terminal · Esc cancels", 1)
            else:
                final = page == pages - 1
                self.put(0, 0, f" {title}  {page + 1}/{pages}", 1)
                start = page * capacity
                for i, row in enumerate(rows[start : start + capacity]):
                    self.put(i + 1, 1, row)
                navigation = " ↑↓ Pages · PgUp/PgDn ·" if pages > 1 else ""
                self.put(self.height - 4, 0, navigation + " Esc Cancel", 5)
                scope = " Once only"
                if remember is not None:
                    mark = "x" if remember else " "
                    scope = f" [{mark}] Remember this session (Space)"
                self.put(self.height - 3, 0, scope, 4)
                if final:
                    self.put(self.height - 2, 0, " Type yes · Enter to confirm", 2)
                    self.put(self.height - 1, 0, " " + text + "▏", 3)
                else:
                    self.put(self.height - 2, 0, " ↓ Next page to continue", 2)
            win.refresh()
            try:
                key = _read(win)
            except curses.error:
                continue
            if key == "\x1b":
                return None
            if key == curses.KEY_RESIZE or win.getmaxyx() != size:
                size = None
                continue
            if key == curses.KEY_MOUSE:
                event = mouse()
                if not event or not rows:
                    continue
                kind, x, y = event
                if kind == "click":
                    if y != self.height - 3 or not 1 <= x < len(scope):
                        continue
                    key = " "
                else:
                    key = curses.KEY_DOWN if kind == "down" else curses.KEY_UP
            if not rows:
                continue
            if key in (
                curses.KEY_DOWN,
                curses.KEY_NPAGE,
                curses.KEY_UP,
                curses.KEY_PPAGE,
            ):
                delta = 1 if key in (curses.KEY_DOWN, curses.KEY_NPAGE) else -1
                page = max(0, min(pages - 1, page + delta))
                text = ""
            elif key == " " and remember is not None:
                remember, text = not remember, ""
            elif final:
                if key in ("\n", "\r", curses.KEY_ENTER):
                    if text.lower() != "yes":
                        return None
                    if remember is not None:
                        return "session" if remember else "once"
                    return True
                if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                    text = text[:-1]
                elif key == "\x15":
                    text = ""
                elif isinstance(key, str) and key.isprintable() and len(text) < 4:
                    text += key

    def ask(self, label, value="", *, secret=False, limit=4096):
        return self.dialog(
            label, [], "OK", value=str(value), secret=secret, limit=limit
        )

    def dialog(
        self,
        title,
        lines,
        accept,
        *,
        value=None,
        secret=False,
        limit=4096,
        info=False,
        remember=None,
        review=None,
    ):
        win = self.window
        # Return control to Python periodically even when SIGINT arrives
        # between the screen refresh and curses entering its blocking read.
        win.timeout(1000)
        editing = value is not None
        confirm = not editing and not info
        text = value or ""
        pos = len(text)
        paste_error = ""
        offset = 0
        review_width = None
        if secret:
            title = "Sign in"
            accept = "Sign in"
        elif editing:
            accept = "Apply"
        while True:
            self.height, self.cols = win.getmaxyx()
            w = min(92 if review else 60, self.cols - 4)
            if w < 26 or self.height < 10:
                if review is not None:
                    return self._paged_confirmation(title, [*lines, *review], remember)
                # A resize can be transient. Keep the editor and its cursor
                # alive without exposing the draft or accepting a blind action.
                win.erase()
                self.put(0, 0, "Resize terminal · Esc cancels", 1)
                win.refresh()
                try:
                    key = _read(win)
                except curses.error:
                    continue
                if key == "\x1b":
                    return None
                if key == curses.KEY_MOUSE:
                    mouse()
                continue
            inner = w - 6
            if info:
                if review_width != inner:
                    review_width = inner
                    body = []
                    for item in lines:
                        for chunk in textwrap.wrap(clean(item), inner) or [""]:
                            # textwrap counts characters. Keep wide values fully
                            # visible when reviewing code in a narrow terminal.
                            while width(chunk) > inner:
                                end = len(fit(chunk, inner)) - 1
                                body.append(chunk[:end])
                                chunk = chunk[end:]
                            body.append(chunk)
            else:
                body = [
                    chunk
                    for line in lines
                    for chunk in textwrap.wrap(clean(line), inner)
                ]
            if review:
                body.extend(_review_rows(review, inner))
            if secret:
                body = ["Authorization"]
            if remember is not None:
                checkbox = len(body)
                mark = "x" if remember else " "
                body.extend(
                    textwrap.wrap(f"[{mark}] Remember for this session (Space)", inner)
                )
                checkbox_end = len(body)
            if confirm:
                body.append("Type yes or click Confirm")
            h = min(self.height - 1, 7 + len(body) + (0 if info else 2))
            capacity = h - 7 - (0 if info else 2)
            # Keep the same inputs and binding advice when the full review
            # needs more space than the centered dialog can provide.
            if review is not None and (
                len(body) > capacity
                or any(width(row) > inner for row in body)
                or any(not line.isprintable() for line in lines)
            ):
                return self._paged_confirmation(title, [*lines, *review], remember)
            if not info and len(body) > capacity:
                self.message = "Enlarge the terminal to review this action."
                return None
            offset = min(max(offset, 0), max(0, len(body) - capacity))
            x = (self.cols - w) // 2
            y = (self.height - h) // 2
            # A quiet background keeps adjacent controls out of the dialog.
            win.erase()
            self.put(0, 0, "  hug   /   Terminal", 5)

            def line(row, content, color=0, x=x, y=y, w=w):
                self.put(y + row, x, "│", 2, 1)
                self.put(y + row, x + 1, content, color, w - 2)
                self.put(y + row, x + w - 1, "│", 2, 1)

            self.put(y, x, "╭" + "─" * (w - 2) + "╮", 2, w)
            for row in range(1, h - 1):
                line(row, "")
            self.put(y + h - 1, x, "╰" + "─" * (w - 2) + "╯", 2, w)
            line(
                1,
                "  "
                + fit(
                    title + ("   F4 New line" if editing and not secret else ""), w - 9
                ),
                1,
            )
            self.put(y + 1, x + w - 5, " × ", 1, 3)
            for i, part in enumerate(body[offset : offset + capacity]):
                line(
                    3 + i,
                    "  " + part,
                    2 if secret or (confirm and i == len(body) - 1) else 0,
                )
            if remember is not None:
                for i in range(checkbox, checkbox_end):
                    line(3 + i, "  " + body[i], 4)
            field = y + h - 5
            if not info:
                shown = "•" * len(text) if secret else clean(text)
                if editing and not secret:
                    shown = clean(text.replace("\n", "↵").replace("\t", "→"))
                start = pos
                used = 0
                while start and used + width(shown[start - 1]) < inner - 3:
                    start -= 1
                    used += width(shown[start])
                self.put(field, x + 3, " " + shown[start:], 3, inner)
                hint = "Enter  Confirm    Esc  Back"
                if editing:
                    # The smallest editor has 20 cells for both shortcuts.
                    hints = (
                        "Ctrl+U  Clear   ·   Enter  Apply",
                        "Ctrl+U Clear · Enter Apply",
                        "^U Clear Enter Apply",
                    )
                    if secret:
                        hints = (
                            "Masked   ·   Enter to sign in",
                            "Masked · Enter to sign in",
                            "Masked Enter Sign in",
                        )
                    hint = next(item for item in hints if width(item) <= inner)
                self.put(field + 1, x + 3, paste_error or hint, 5, inner)
            elif len(body) > capacity:
                line(h - 3, f"  ↑↓ PgUp/Dn  {offset + capacity}/{len(body)}", 5)
            buttons = []
            for label, ok in [(accept, True), ("Cancel", False)]:
                if info and not ok:
                    continue
                size = len(label) + 4
                left = x + w - 3 - size if ok else x + 3
                self.put(y + h - 2, left, "  " + label + "  ", 6 if ok else 4, size)
                buttons.append((left, left + size, ok))
            if not info:
                win.move(field, x + 4 + used)
                with suppress(curses.error):
                    curses.curs_set(1)
            win.refresh()
            try:
                key = _read(win, paste_limit=limit - len(text) if editing else None)
                paste_error = ""
                if isinstance(key, _Paste):
                    if key.text is None or (secret and not key.text.isprintable()):
                        paste_error = "Paste rejected. Check length and controls."
                        continue
                    text = text[:pos] + key.text + text[pos:]
                    pos += len(key.text)
                    continue
            except curses.error:
                continue
            finally:
                with suppress(curses.error):
                    curses.curs_set(0)
            if key == curses.KEY_RESIZE:
                if review is not None:
                    text, pos = "", 0
                continue
            if remember is not None and key == " ":
                remember = not remember
                continue
            if key == "\x1b":
                return None
            if key == curses.KEY_MOUSE:
                event = mouse()
                if not event:
                    continue
                kind, mx, my = event
                if kind != "click":
                    if info:
                        offset += 1 if kind == "down" else -1
                    continue
                if my == y + 1 and x + w - 5 <= mx < x + w - 2:
                    return None
                if (
                    remember is not None
                    and y + 3 + checkbox <= my < y + 3 + checkbox_end
                    and x + 3 <= mx < x + w - 3
                ):
                    remember = not remember
                    continue
                if my == y + h - 2:
                    for left, right, ok in buttons:
                        if left <= mx < right:
                            if not ok:
                                return None
                            if remember is not None:
                                return "session" if remember else "once"
                            return text if editing else True
                if not info and my == field and x + 3 <= mx < x + w - 3:
                    pos = start
                    while (
                        pos < len(shown) and width(shown[start : pos + 1]) <= mx - x - 4
                    ):
                        pos += 1
                continue
            if info:
                if key in ("\n", "\r", curses.KEY_ENTER):
                    return True
                if key == "q":
                    return None
                offset += {
                    curses.KEY_DOWN: 1,
                    curses.KEY_UP: -1,
                    curses.KEY_NPAGE: capacity,
                    curses.KEY_PPAGE: -capacity,
                    curses.KEY_HOME: -offset,
                    curses.KEY_END: len(body),
                }.get(key, 0)
                continue
            if key in ("\n", "\r", curses.KEY_ENTER):
                if remember is not None:
                    if text.lower() != "yes":
                        return None
                    return "session" if remember else "once"
                return text if editing else text.lower() == "yes"
            if key in (curses.KEY_BACKSPACE, "\b", "\x7f") and pos:
                start = shift(text, pos, -1)
                text = text[:start] + text[pos:]
                pos = start
            elif key == curses.KEY_DC:
                text = text[:pos] + text[shift(text, pos, 1) :]
            elif key == "\x15":
                text = ""
                pos = 0
            elif key in (curses.KEY_HOME, "\x01"):
                pos = 0
            elif key in (curses.KEY_END, "\x05"):
                pos = len(text)
            elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
                pos = shift(text, pos, 1 if key == curses.KEY_RIGHT else -1)
            elif key == curses.KEY_F4 and editing and not secret and len(text) < limit:
                text = text[:pos] + "\n" + text[pos:]
                pos += 1
            elif key in (curses.KEY_UP, curses.KEY_DOWN) and editing and not secret:
                pos = shift_line(text, pos, 1 if key == curses.KEY_DOWN else -1)
            elif isinstance(key, str) and key.isprintable() and len(text) < limit:
                text = text[:pos] + key + text[pos:]
                pos += 1

    def jump_to(self):
        query = self.ask("Find a control · blank lists all", limit=128)
        if query is None:
            return
        matches = [
            (i, text)
            for i, (text, action, _) in enumerate(self.rows)
            if action and query.casefold() in text.casefold()
        ]
        if not matches:
            self.message = "No matching controls."
            return
        choice = menu(self, "Jump to control", [text for _, text in matches])
        if choice is not None:
            self.index = matches[choice][0]

    def step(self, direction):
        for n in range(1, len(self.rows) + 1):
            i = (self.index + direction * n) % len(self.rows)
            if self.rows[i][1]:
                self.index = i
                break

    def control_positions(self, label):
        return [
            i
            for i, (text, action, _) in enumerate(self.rows)
            if action and text == label
        ]

    def loop(self, app):
        curses.curs_set(0)
        rendered_width = None
        while not self.stopped:
            self.height, self.cols = self.window.getmaxyx()
            # Wrapped text and stacked tables move controls on resize, even
            # when a nested dialog consumed KEY_RESIZE. Match the same
            # occurrence of the label so repeated forms keep their focus.
            focus = None
            index = self.index
            if (
                rendered_width != self.cols
                and 0 <= index < len(self.rows)
                and self.rows[index][1]
            ):
                label = self.rows[index][0]
                focus = self.control_positions(label).index(index)
            rendered_width = self.cols
            self.rows = []
            self.labels = []
            self.commands = []
            self.typeahead = False
            self.shortcuts = {}
            self.shortcut("F1", "Help", self.help, "?")
            app.render(self)
            if focus is not None and self.index == index:
                matches = self.control_positions(label)
                if focus < len(matches):
                    self.index = matches[focus]
            ready = self.draw(app)
            self.window.timeout(1000)
            try:
                c = _read(self.window)
            except curses.error:
                app.tick(self)
                continue
            if (c == "q" and not ready) or (
                c == "\x1b" and "Esc" not in self.shortcuts
            ):
                return 0
            if not ready:
                if c == curses.KEY_MOUSE:
                    mouse()
                continue
            key = {
                "\x1b": "Esc",
                curses.KEY_F1: "F1",
                curses.KEY_F2: "F2",
                curses.KEY_F3: "F3",
                curses.KEY_F4: "F4",
                curses.KEY_F5: "F5",
                curses.KEY_F10: "F10",
                curses.KEY_LEFT: "←",
                curses.KEY_RIGHT: "→",
            }.get(c, c)
            if key in self.shortcuts:
                self.shortcuts[key]()
            elif c == curses.KEY_MOUSE:
                self.click(mouse())
            elif c in ("\n", "\r", curses.KEY_ENTER, " ") and self.rows:
                if self.rows[self.index][1]:
                    self.select(self.index)
                else:
                    self.step(1)
            elif c in ("\t", curses.KEY_BTAB):
                self.step(1 if c == "\t" else -1)
            elif c in (curses.KEY_DOWN, curses.KEY_UP) or (
                not self.typeahead and c in ("j", "k")
            ):
                self.index += 1 if c in (curses.KEY_DOWN, "j") else -1
            elif c in (curses.KEY_NPAGE, curses.KEY_PPAGE):
                self.scroll((self.height - 5) * (1 if c == curses.KEY_NPAGE else -1))
            elif c in (curses.KEY_HOME, curses.KEY_END):
                self.index = 0 if c == curses.KEY_HOME else len(self.rows) - 1
            elif isinstance(c, str) and c in "123456789" and int(c) <= len(self.labels):
                self.switch(int(c) - 1)
            elif c == "\x10" and not self.back:
                self.jump_to()
            else:
                app.key(self, c)
        return 0


class AccessEnded(Exception):
    """Exit the protected session without painting another frame."""


def appearance(layers, cols):
    axes = {"terminal", "narrow" if cols < 60 else "wide"}
    if sys.platform.startswith("linux"):
        axes.add("linux")
    if sys.platform == "darwin":
        axes.add("macos")
    style = {}
    for layer in layers:
        rules = layer.get("rules", {})
        style.update(rules.get("shared", {}))
        for selector in sorted(rules, key=lambda key: len(key.split("+"))):
            if set(selector.split("+")) <= axes:
                style.update(rules[selector])
    return style


def menu(screen, title, items, *, wrap=False):
    """A nested, local choice. Esc cancels without touching the draft."""

    class Choices:
        refreshable = False
        result = None

        def render(self, s):
            for i, text in enumerate(items):
                if wrap:
                    first, *rest = textwrap.wrap(text, max(12, s.cols - 11))
                    s.button(first, self.pick, s, i)
                    for line in rest:
                        s.line(" " + line)
                else:
                    s.button(text, self.pick, s, i)
            s.button("Cancel", s.stop)

        def pick(self, s, index):
            self.result = index
            s.stop()

        def tick(self, s):
            pass

        def key(self, s, c):
            pass

    choices = Choices()
    choices.title = title
    nested = Screen(screen.window)
    nested.back = True
    nested.loop(choices)
    return choices.result


def selected_bytes(path, limit):
    """Read a selected regular file once. Never wait on a pipe or follow a leaf link."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        meta = os.fstat(stream.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > limit:
            raise ValueError
        contents = stream.read(limit + 1)
        if len(contents) > limit:
            raise ValueError
    return {"base64": base64.b64encode(contents).decode("ascii")}


def projection(node, cols, columns, rows):
    views = node.get("presentation") or {}
    config = appearance(
        [
            {
                "rules": {
                    **{
                        k: v
                        for k, v in views.items()
                        if k in ("shared", "wide", "narrow") and v
                    },
                    **views.get("targets", {}),
                }
            }
        ],
        cols,
    )
    names = node.get("field_names", [])
    if "fields" not in config:
        return columns, rows
    if len(names) != len(columns) or not set(config["fields"]) <= set(names):
        return [], []
    indices = [names.index(name) for name in config["fields"]]
    return [columns[i] for i in indices], [[row[i] for i in indices] for row in rows]


def metrics(rows):
    """Only offer a chart when every populated cell is a finite decimal."""
    for i, values in enumerate(zip(*rows)):
        try:
            numbers = [
                Decimal(str(v)) if v not in ("", "—", None) else None for v in values
            ]
        except InvalidOperation:
            continue
        if any(n is not None for n in numbers) and all(
            n is None or (n.is_finite() and abs(n.adjusted()) <= 100) for n in numbers
        ):
            yield i, numbers


def chart(screen, columns, rows):
    candidates = dict(metrics(rows))
    selected = menu(
        screen, "Plot one column · current page", [columns[i] for i in candidates]
    )
    if selected is None:
        return
    index = list(candidates)[selected]
    numbers = candidates[index]
    peak = max((abs(v) for v in numbers if v is not None), default=0) or Decimal(1)

    class Chart:
        title = columns[index] + " · current page"
        refreshable = False

        def render(self, s):
            for row, value in zip(rows, numbers):
                s.paragraph(
                    " · ".join(
                        clean(cell)
                        for j, cell in enumerate(row)
                        if j != index and cell != ""
                    )
                )
                size = min(44, max(1, s.cols - width(clean(row[index])) - 13))
                bar = (
                    "—"
                    if value is None
                    else "0"
                    if not value
                    else ("−" if value < 0 else "")
                    + "█" * max(1, round(abs(value) / peak * size))
                )
                s.line(f"{row[index]}  {bar}", color=2)
            s.button("Back", s.stop)

        def tick(self, s):
            pass

        def key(self, s, c):
            pass

    nested = Screen(screen.window)
    nested.back = True
    nested.loop(Chart())


def record_lines(columns, row, cols):
    text = "   ·   ".join(
        f"{label}: {clean(cell)}" for label, cell in zip(columns, row)
    )
    if width(text) <= cols - 9:
        return [text]
    return [f"{label}: {clean(cell)}" for label, cell in zip(columns, row)]


def flatten(node):
    if node["kind"] == "tool":
        control = dict(node["control"])
        if node.get("initial_target"):
            control["initial_target"] = True
        yield from flatten(control)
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
        self.access = None
        self.labels = {}
        self.jump = None
        self.advance = None
        self.open(session.respond({"action": "open"}))

    def request(self, action, **params):
        if self.nav:
            params["view"] = self.nav["view"]
        if self.access:
            params["access"] = self.access
        reply = self.session.respond({"action": action, **params})
        if reply.get("denied"):
            self.drafts.clear()
            self.results.clear()
            self.tables.clear()
            self.labels.clear()
            self.nodes = []
            self.access = None
            raise AccessEnded
        return reply

    def open(self, data):
        if self.access:
            self.drafts.clear()
            self.results.clear()
        # A retained ID is stable, but another page may have renamed it.
        # Show the ID until the user explicitly looks up a fresh label.
        self.labels.clear()
        self.nav = data.get("navigation", {})
        self.project = data.get("project")
        self.nodes = list(flatten(data["root"])) if "root" in data else []
        self.jump = None
        self.queries = {}
        self.pages = {}
        self.editors = {n["edit"]["id"]: n["edit"] for n in self.nodes if n.get("edit")}
        self.layers = data.get("root", {}).get("appearance", [])
        self.initial = True
        self.focus = None
        self.filters = {}
        self.tables = {}
        self.title = next(
            (
                m["text"]
                for m in self.nav.get("menu", [])
                if m.get("path") and m["path"] == self.nav.get("route")
            ),
            "Protected page" if self.access else self.nav.get("route") or "Terminal",
        )
        self.notice = data.get("error", "")
        self.locked = bool(data.get("sign_in"))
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
        if not reply.get("error"):
            self.pages[node["id"]] = page
        self.tables[node["id"]] = (reply, time.monotonic())

    def tick(self, screen):
        for node in self.nodes:
            if node["kind"] == "table" and node.get("every"):
                reply, last = self.tables[node["id"]]
                if not reply.get("error") and time.monotonic() - last >= node["every"]:
                    self.read(node)

    def key(self, screen, key):
        if key == curses.KEY_F5:
            self.labels.clear()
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

    def project_search(self, s):
        query = s.ask("Search project", limit=128)
        if query and query.strip():
            self.go(s, "search", query=query)

    def picker(self, s, p):
        s.heading(p.get("module") or "Project")
        s.line("Review local sources before importing.")
        s.button("Search project", self.project_search, s)
        if "matches" in p:
            s.button("Browse", partial(self.go, s, "browse", module=p.get("scope", "")))
            if not p["matches"]:
                s.line("No matching tools.")
            for item in p["matches"]:
                s.button(
                    f"{item['module']}.{item['name']}",
                    partial(self.go, s, "browse", module=item["module"]),
                )
            return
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

    def login(self, s):
        value = s.ask("Sign in · authorization", secret=True, limit=8192)
        if not value:
            return
        reply = self.session.respond({"action": "sign_in", "authorization": value})
        if "access" not in reply or "root" not in reply:
            s.message = "Sign-in declined. Check access."
            return
        self.access = reply["access"]
        self.open(reply)
        s.index = s.top = 0

    def choose_reference(self, s, key, field, values):
        name = field["name"]
        query = s.ask(field["label"] + " · Search (empty for all)", limit=100)
        if query is None:
            return
        args = {"id": key[1], "field": name, "query": query}
        while True:
            result = self.request("lookup", **args)
            items = result.get("items", [])
            if not items:
                s.message = result.get("error", "No matching choices.")
                return
            labels = [f"{item['label']} · #{item['id']}" for item in items]
            if result.get("next"):
                labels.append("More choices")
            i = menu(s, field["label"], labels)
            if i is None:
                return
            if i < len(items):
                values[name] = items[i]["id"]
                self.labels[key, name] = (values[name], labels[i])
                return
            args["page"] = result["next"]

    def select_row(self, s, edit, row):
        key = (self.nav.get("route"), edit["id"])
        if self.drafts.get(key) and not s.confirm(
            "Discard the current draft and load this row?"
        ):
            return
        self.drafts[key] = {name: row[index] for name, index in edit["fields"].items()}
        self.results.pop(key, None)
        self.jump = edit["id"]
        s.message = "Review the selected row. Submit to save."

    def clear_row(self, key):
        self.drafts.pop(key, None)
        self.results.pop(key, None)

    def search(self, s, node):
        key = node["id"]
        query = s.ask(
            "Find on this page · clear with Ctrl+U",
            self.queries.get(key, ""),
            limit=128,
        )
        if query is not None:
            self.queries[key] = query

    def edit_field(self, s, key, field, values):
        name = field["name"]
        if field["kind"] == "file":
            path = s.ask(f"Local file · up to {field['max_bytes']} bytes", limit=2048)
            if path and s.confirm(
                "Read "
                + path
                + " into this draft? Submit separately to send its contents."
            ):
                try:
                    values[name] = selected_bytes(path, field["max_bytes"])
                except (ValueError, OSError):
                    s.message = "Choose a readable regular file within the size limit."
        elif field.get("reference"):
            self.choose_reference(s, key, field, values)
        elif field["kind"] in ("records", "strings"):
            self.collection(s, key, field, values)
        elif field.get("choices"):
            options = field["choices"]
            i = menu(s, field["label"], list(map(str, options)))
            if i is not None:
                values[name] = str(options[i])
        else:
            if self.edit(s, field, values) and values is self.drafts.get(key):
                self.advance = (key, name)

    def collection(self, s, key, field, values):
        name = field["name"]
        items = list(values.get(name) or [])
        while True:
            choices = [f"{i + 1}  {v}" for i, v in enumerate(items)]
            actions = ["Add item", "Use this list"]
            i = menu(s, field["label"], choices + actions)
            if i is None:
                return
            if i == len(items) + 1:
                values[name] = items
                return
            if i < len(items):
                action = menu(s, "Item " + str(i + 1), ["Edit", "Remove"])
                if action is None:
                    continue
                if action == 1:
                    items.pop(i)
                    continue
            elif len(items) >= field["max_items"]:
                s.message = "Maximum list size reached."
                return
            if field["kind"] == "strings":
                value = s.ask("Item", items[i] if i < len(items) else "")
                if value is None:
                    continue
            else:
                value = dict(items[i]) if i < len(items) else {}
                fields = field["item_fields"]
                while True:
                    position = menu(
                        s,
                        "Edit item",
                        [f"{f['label']}  {value.get(f['name'], '')}" for f in fields]
                        + ["Keep item"],
                    )
                    if position is None:
                        return
                    if position == len(fields):
                        break
                    self.edit_field(s, key, fields[position], value)
            items[i : i + 1] = [value]

    def edit(self, s, field, values):
        name = field["name"]
        value = values.get(name, field.get("default"))
        if field["kind"] == "bool":
            value = str(value).lower() != "true"
        else:
            value = s.ask(field["label"], "" if value is None else value)
            if value is None:
                return
        values[name] = value
        return True

    def submit(self, s, form, key, values):
        if (form.get("destructive") or form.get("confirmation")) and not s.confirm(
            form.get("confirmation") or "Continue?"
        ):
            return
        if form["id"] in self.editors and not s.confirm(
            "Save changes to the selected row?"
        ):
            return
        if any(
            f["kind"] == "file" and values.get(f["name"]) for f in form["fields"]
        ) and not s.confirm("Send the selected file to this function?"):
            return
        inputs = form_inputs(form["fields"], values)
        if getattr(self.session, "script", False):
            from .extensions import execution

            s.message = "Running…   Esc Cancel   q Quit"
            s.draw(self)
            s.window.timeout(0)

            def cancel():
                try:
                    key = s.window.get_wch()
                except curses.error:
                    return False
                if key == "q":
                    s.stop()
                return key in ("q", "\x1b")

            try:
                with execution(lambda progress: None, cancel):
                    reply = self.request("submit", id=form["id"], values=inputs)
            finally:
                s.window.timeout(1000)
        else:
            reply = self.request("submit", id=form["id"], values=inputs)
        self.results[key] = reply
        if "result" not in reply:
            s.message = reply.get("error", "Check the outcome before retrying.")
            return
        s.message = "Completed · " + form["title"]
        if form["id"] in self.editors:
            values.clear()
        for field in form["fields"]:
            if field["kind"] == "file":
                values.pop(field["name"], None)
        if form.get("focus_on_success"):
            self.focus = (form["id"], form["focus_on_success"])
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

        def change(name, action, *args):
            # A cancelled edit keeps the last result. Omission and explicit
            # null are distinct drafts, even when the default is None.
            before = values.get(name, ...)
            action(*args)
            if "result" in reply and values.get(name, ...) != before:
                self.results.pop(key, None)

        s.heading(node["title"])
        if node.get("description"):
            s.paragraph(node["description"])
        locked = set()
        if node["id"] in self.editors:
            edit = self.editors[node["id"]]
            locked = {edit["identity"], edit["revision"]}
            if not locked <= values.keys():
                s.line("Select a row above to edit.")
                return
            s.button("Discard correction", self.clear_row, key)
        for f in node["fields"]:
            if f.get("available_if") and f["available_if"].get("op") != "positive":
                s.line("Use hug ui for " + f["label"] + ".")
                return
        advance = False
        for f in node["fields"]:
            name = f["name"]
            value = values.get(name, f.get("default"))
            if name in locked:
                s.line(f"{f['label']}  {value} · fixed")
                if error := reply.get("errors", {}).get(name):
                    s.paragraph(error)
                continue
            if (self.initial and node.get("initial_field") == name) or self.focus == (
                node["id"],
                name,
            ):
                self.focus = None
                s.index = len(s.rows)
            if condition := f.get("available_if"):
                source = condition["field"]
                default = next(
                    (
                        item.get("default")
                        for item in node["fields"]
                        if item["name"] == source
                    ),
                    None,
                )
                raw = str(values.get(source, default))
                if not raw.isdecimal() or not raw.strip("0"):
                    s.paragraph(f["label"] + " · " + condition["message"])
                    if name in values:
                        s.button("Reset " + f["label"], change, name, values.pop, name)
                    continue
            if f.get("reference") and name in values and value is not None:
                cached = self.labels.get((key, name))
                value = cached[1] if cached and cached[0] == value else f"#{value}"
            if f["kind"] == "file" and isinstance(value, dict):
                value = f"Selected {len(base64.b64decode(value['base64']))} bytes"
            if name in values and value is None:
                value = "null"
            elif value is None and f.get("nullable") and not f["required"]:
                value = "null (default)"
            elif value == "" and name in values:
                value = "(empty text)"
            elif f["kind"] == "bool":
                value = "[x]" if str(value).lower() == "true" else "[ ]"
            elif value is None:
                value = (
                    "choose"
                    if f.get("choices")
                    else "required"
                    if f.get("required")
                    else "optional"
                )
            if advance:
                s.index = len(s.rows)
                advance = False
            s.line(
                f"{f['label']}   ‹ {value} ›",
                partial(change, name, self.edit_field, s, key, f, values),
            )
            if f.get("nullable"):
                s.button("Set null", change, name, values.__setitem__, name, None)
            if name in values and not locked:
                s.button("Reset " + f["label"], change, name, values.pop, name)
            if f.get("hint"):
                s.paragraph(f["hint"])
            if error := reply.get("errors", {}).get(name):
                s.paragraph(error)
            # Resolve focus after rebuilding the form. A new Reset control
            # can occupy the row that previously held the next input.
            if self.advance == (key, name):
                self.advance = None
                advance = True
        if advance or (self.initial and node.get("initial_action")):
            s.index = len(s.rows)
        s.button(node["button"], self.submit, s, node, key, values)
        focus_result = self.initial and node.get("initial_result")
        if focus_result:
            s.index = len(s.rows)
        if focus_result or "result" in reply or reply.get("records"):
            if focus_result or node.get("result_label"):
                s.line(node.get("result_label") or "Result")
            if node.get("result_hint"):
                s.paragraph(node["result_hint"])
        if reply.get("error"):
            s.paragraph(reply["error"])
        if "result" in reply:
            s.paragraph(str(reply["result"]))
        if records := reply.get("records"):
            self.rows(s, records["columns"], records["rows"], node)

    def filter_table(self, node, field):
        values = self.filters[node["id"]]
        choices = field["choices"]
        name = field["name"]
        values[name] = choices[(choices.index(values[name]) + 1) % len(choices)]
        self.next_page(node, None)

    def rows(self, s, columns, rows, node=None):
        if not rows:
            s.line("No entries on this page.")
            return
        cols = s.cols if isinstance(s.cols, int) else 80
        if node:
            columns, rows = projection(node, cols, columns, rows)
            if not columns:
                s.line("Result mapping changed. Review the fields in Studio.")
                return
            query = self.queries.get(node["id"], "")
            s.button(
                "Find on page" + (" · " + query if query else ""), self.search, s, node
            )
            if query:
                rows = [
                    r
                    for r in rows
                    if any(query.casefold() in str(v).casefold() for v in r)
                ]
                if not rows:
                    s.line("No matching entries on this page.")
        if next(metrics(rows), None) is not None:
            s.button("Chart this page", chart, s, columns, rows)
        sizes = (
            [
                max(width(label), *(width(clean(row[i])) for row in rows))
                for i, label in enumerate(columns)
            ]
            if rows
            else []
        )
        grid = bool(sizes) and sum(sizes) + 3 * len(sizes) < cols - 6

        def cells(data):
            return "   ".join(
                clean(value) + " " * (size - width(clean(value)))
                for value, size in zip(data, sizes)
            )

        if grid:
            s.line(cells(columns), color=2)
        for row in rows:
            if node and (edit := node.get("edit")):
                s.button(
                    "Edit · " + str(row[edit["fields"][edit["identity"]]]),
                    self.select_row,
                    s,
                    edit,
                    row,
                )
            if grid:
                s.line(cells(row))
                continue
            for line in record_lines(columns, row, cols):
                s.paragraph(line)
            s.line("")

    def render(self, s):
        if self.locked:
            s.button("Sign in", self.login, s)
            return
        if isinstance(s, Screen):
            style = appearance(self.layers, s.cols)
            if accent := self.nav.get("theme", {}).get("accent"):
                style["accent"] = accent
            s.theme(style)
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
        group = None
        for node in self.nodes:
            if node.get("group") and node["group"] != group:
                group = node["group"]
                s.heading(group)
            if (self.jump and self.jump == node.get("id")) or (
                self.initial
                and (node.get("initial_target") or node.get("initial_result"))
            ):
                s.index = len(s.rows)
                self.jump = None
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
                    self.rows(s, node["columns"], reply["rows"], node)
                s.button("Refresh", self.read, node)
                if self.pages.get(node["id"]):
                    s.button("First page", self.next_page, node, None)
                if reply.get("next"):
                    s.button("Next page", self.next_page, node, reply["next"])
            elif kind in ("spacer", "divider"):
                s.line("─" * (s.cols - 9) if kind == "divider" else "")
            elif node.get("text"):
                s.paragraph(node["text"])
            elif kind == "image":
                s.line(node.get("alt", "Image"))

        self.initial = False

    def next_page(self, node, token):
        self.queries.pop(node["id"], None)
        self.read(node, token)
        self.jump = node["id"]


class _Paste:
    def __init__(self, text):
        self.text = text


def _read(window, delay=1000, *, paste_limit=None):
    """Drain bracketed paste without treating its contents as commands."""
    key = window.get_wch()
    if key != "\x1b" or not isinstance(window, curses.window):
        return key
    window.timeout(50)
    pending = []
    try:
        for expected in "[200~":
            try:
                ch = window.get_wch()
            except curses.error:
                break
            pending.append(ch)
            if ch != expected:
                break
        else:
            window.timeout(1000)
            pasted = []
            tail = ""
            invalid = False
            while not tail.endswith("\x1b[201~"):
                try:
                    ch = window.get_wch()
                except curses.error:
                    with suppress(curses.error):
                        window.addnstr(
                            0,
                            0,
                            "Waiting for paste end. Ctrl+C exits",
                            max(0, window.getmaxyx()[1] - 1),
                        )
                        window.refresh()
                    continue
                if not isinstance(ch, str):
                    invalid |= ch != curses.KEY_RESIZE
                    continue
                if len(tail) == 6 and paste_limit is not None:
                    if len(pasted) >= paste_limit * 2 or not (
                        tail[0].isprintable() or tail[0] in "\t\r\n"
                    ):
                        invalid = True
                    else:
                        pasted.append(tail[0])
                tail = tail[-5:] + ch
            if paste_limit is None:
                return curses.KEY_RESIZE
            text = "".join(pasted).replace("\r\n", "\n").replace("\r", "\n")
            return _Paste(None if invalid or len(text) > paste_limit else text)
        for part in reversed(pending):
            (curses.ungetch if isinstance(part, int) else curses.unget_wch)(part)
        return key
    finally:
        window.timeout(delay)


def _components(screen, view):
    win = screen.window
    tones = {"strong": 1, "focus": 3, "accent": 2, "button": 4, "muted": 5}
    mapping = {
        curses.KEY_LEFT: "Left",
        curses.KEY_RIGHT: "Right",
        curses.KEY_UP: "Up",
        curses.KEY_DOWN: "Down",
        curses.KEY_HOME: "Home",
        curses.KEY_END: "End",
        curses.KEY_NPAGE: "PageDown",
        curses.KEY_PPAGE: "PageUp",
        curses.KEY_DC: "Delete",
        curses.KEY_BACKSPACE: "Backspace",
        curses.KEY_ENTER: "Enter",
        curses.KEY_BTAB: "BackTab",
        "\t": "Tab",
        "\n": "Enter",
        "\r": "Enter",
        "\x1b": "Escape",
        "\x10": "Ctrl+p",
        "\x7f": "Backspace",
        "\b": "Backspace",
        **{curses.KEY_F0 + i: f"F{i}" for i in range(1, 13)},
    }
    with suppress(curses.error):
        curses.curs_set(0)
    while True:
        h, w = win.getmaxyx()
        win.erase()
        for span in view.frame(w, h):
            attr = screen.colors[tones.get(span.tone, 0)]
            if span.tone == "focus":
                attr |= curses.A_BOLD | curses.A_UNDERLINE
            with suppress(curses.error):
                win.addstr(span.y, span.x, span.text, attr)
        win.refresh()
        delay = int(view.interval * 1000) if view.interval else 500
        win.timeout(delay)
        while True:
            try:
                event = _read(win, delay, paste_limit=view.paste_limit)
                break
            except curses.error:
                # A resize may arrive between painting and entering wget_wch.
                # Let ncurses consume the pending signal without idle repaints.
                if view.interval or win.getmaxyx() != (h, w):
                    event = curses.KEY_RESIZE
                    break
        if view.error:
            return 1
        if event == curses.KEY_RESIZE:
            continue
        if isinstance(event, _Paste):
            view.paste(event.text)
        elif event == curses.KEY_MOUSE:
            pointer = mouse()
            if pointer:
                kind, x, y = pointer
                if kind == "click":
                    view.click(x, y)
                else:
                    view.key("PageUp" if kind == "up" else "PageDown")
        elif w < 10 or h < 4:
            if event in ("q", "\x1b"):
                return 0
        else:
            key = mapping.get(event, event)
            if isinstance(key, str) and view.key(key) is False:
                return 0


def _terminal(host):
    try:
        sys.stdout.write("\x1b[?2004h")
        sys.stdout.flush()
        return curses.wrapper(host)
    finally:
        sys.stdout.write("\x1b[?2004l")
        sys.stdout.flush()


def _interactive():
    """Say so before anything changes the terminal."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.getenv("TERM") in (
        None,
        "",
        "dumb",
    ):
        raise RuntimeError("Open an interactive terminal or use View with ui.session.")


def form(function):
    """Edit the inputs of a function and submit them, as often as you like."""
    from ._tui_form import Form

    shown = Form(function)
    _interactive()
    return _terminal(lambda window: Screen(window).loop(shown))


def run(session, *, state=None, options=None):
    """Show a page of hug.ui, or a session that already runs, until it ends."""
    if callable(session):
        from ._ui import ui

        _interactive()
        options = options or getattr(session, "__hug_terminal__", None)
        opened = ui.session(session, state=state)
        try:
            return _terminal(lambda window: _page(window, opened, options))
        finally:
            opened.close()

    def host(window):
        if getattr(session, "windows", None) is None:
            return Screen(window).loop(Application(session))
        given = options or getattr(session, "terminal_options", None)
        return _page(window, session, given)

    return _terminal(host)


def _page(window, session, options):
    view = View(session, options, ascii_only=bool(os.getenv("HUG_ASCII")))
    try:
        return _components(Screen(window), view)
    finally:
        view.close()


def main():
    from . import _worker

    _worker._handshake(sys.argv.pop(1))
    parser = argparse.ArgumentParser(prog="hug tui", allow_abbrev=False)
    parser.add_argument("--script", action="store_true")
    parser.add_argument("--explicit", action="store_true")
    parser.add_argument("--page")
    parser.add_argument("--sign-in", action="store_true")
    parser.add_argument("--project-review")
    parser.add_argument("--project-browser", action="store_true")
    parser.add_argument("--package")
    parser.add_argument("--page-param", action="append")
    for option in ("node", "tool", "block", "field"):
        parser.add_argument("--focus-" + option)
    for option in ("action", "result"):
        parser.add_argument("--focus-" + option, action="store_true")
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
    from . import _app_session as runtime
    from ._explorer import Explorer, explorer_target

    os.umask(0o077)
    try:
        try:
            target = explorer_target(sys.argv[1:])
        except ValueError as exc:
            parser.error(clean(exc))
        if target:
            from ._tui_explorer import Library

            try:
                library = Library(Explorer(target, local_results=True))
            except ValueError as exc:
                parser.error(clean(exc))
            try:
                return _terminal(lambda window: Screen(window).loop(library))
            finally:
                library.close()
        return runtime.main(terminal=run)
    except AccessEnded:
        parser.error(
            "Access ended. Check the outcome before retrying. Reopen to sign in."
        )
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
