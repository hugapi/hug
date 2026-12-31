"""Adapters for a foreign host. Optional imports stay inside the entry points."""


def rich_frame(view, width, height):
    """Return a Rich Text renderable. Never interpret labels as markup or ANSI."""
    from rich.text import Text

    from ._terminal_view import clip, clusters

    styles = {
        "accent": "bold cyan",
        "focus": "reverse bold",
        "button": "reverse",
        "strong": "bold",
        "muted": "dim",
    }
    result = Text(no_wrap=True, overflow="crop")
    rows = [{} for _ in range(height)]
    for span in view.frame(width, height):
        x = span.x
        row = rows[span.y]
        for part in clusters(span.text):
            size = clip(part, 2)[1]
            for col in range(x, x + size):
                if col in row:
                    old, old_size, _, _ = row[col]
                    for n in range(old, old + old_size):
                        row.pop(n, None)
            for col in range(x, x + size):
                row[col] = (x, size, part, span.tone)
            x += size
    for y, row in enumerate(rows):
        if y:
            result.append("\n")
        for x in range(max(row, default=-1) + 1):
            if x not in row:
                result.append(" ")
            elif row[x][0] == x:
                result.append(row[x][2], style=styles.get(row[x][3], ""))
    return result


def textual_view(session, options=None, **kwargs):
    """Give ownership of a new session to a Textual widget until unmount."""
    from textual.widget import Widget

    from .tui import View

    class Embedded(Widget, can_focus=True):
        view = None
        timer = None

        def on_mount(self):
            self.view = View(session, options)
            self.schedule_frame()

        def schedule_frame(self):
            if self.timer:
                self.timer.stop()
                self.timer = None
            if self.view.interval:
                self.timer = self.set_interval(self.view.interval, self.refresh)
            self.refresh()

        def render(self):
            if not self.view:
                return ""
            return rich_frame(
                self.view, self.content_size.width, self.content_size.height
            )

        def on_key(self, event):
            names = {
                "ctrl+p": "Ctrl+p",
                "shift+tab": "BackTab",
                "pageup": "PageUp",
                "pagedown": "PageDown",
            }
            key = names.get(
                event.key, event.character if event.is_printable else event.key.title()
            )
            if self.view.key(key, embedded=True):
                event.stop()
                event.prevent_default()
            self.schedule_frame()

        def on_paste(self, event):
            event.stop()
            self.view.paste(event.text)
            self.schedule_frame()

        def on_click(self, event):
            self.focus()
            point = event.get_content_offset(self)
            if point is not None:
                self.view.click(point.x, point.y)
                self.schedule_frame()

        def on_unmount(self):
            if self.timer:
                self.timer.stop()
            if self.view:
                self.view.close()
                self.view = None

    return Embedded(**kwargs)
