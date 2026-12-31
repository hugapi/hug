"""Run with python shell.py. Textual owns the only event loop."""

from app import mix
from field_meter import Meter
from textual.app import App
from textual.widgets import Footer, Header

from hug import tui, ui
from hug.terminal_interop import textual_view


class Desk(App):
    TITLE = "Sound desk"
    BINDINGS = [("q", "quit", "Close")]  # noqa: RUF012

    def compose(self):
        yield Header()
        yield textual_view(ui.session(mix), tui.Options(widgets={"field.meter": Meter}))
        yield Footer()


if __name__ == "__main__":
    Desk().run()
