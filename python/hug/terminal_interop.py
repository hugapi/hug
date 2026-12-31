"""Adapters for a foreign host. Optional imports stay inside the entry points."""


def rich_frame(view, width, height):
    """Return a Rich Text renderable. Never interpret labels as markup or ANSI."""
    from rich.text import Text

    from .tui import width as cells

    styles = {
        "accent": "bold cyan",
        "focus": "reverse bold",
        "button": "reverse",
        "strong": "bold",
        "muted": "dim",
    }
    result = Text(no_wrap=True, overflow="crop")
    y = x = 0
    for span in sorted(view.frame(width, height), key=lambda s: (s.y, s.x)):
        if span.y > y:
            result.append("\n" * (span.y - y))
            y = span.y
            x = 0
        result.append(" " * max(0, span.x - x))
        result.append(span.text, style=styles.get(span.tone, ""))
        x = span.x + cells(span.text)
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
            if self.view.key(key):
                event.stop()
                event.prevent_default()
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
