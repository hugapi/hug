"""Explicit terminal applications and headless component sessions."""

import os
import sys

from hug_core import InputError, require

from ._terminal_view import Canvas, Options, View, Widget, configure
from ._ui import UI

require("@VERSION@")
__all__ = [
    "Canvas",
    "InputError",
    "Options",
    "View",
    "Widget",
    "configure",
    "form",
    "run",
    "ui",
]


class _TerminalUI(UI):
    @staticmethod
    def checkbox(*args, **kwargs):
        raise NotImplementedError(
            "Use a button for terminal toggles. Install full hug[ui] for component v2 checkboxes."
        )


ui = _TerminalUI()


def _host():
    if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.getenv("TERM") in (
        None,
        "",
        "dumb",
    ):
        raise RuntimeError("Open an interactive terminal or use View with ui.session.")
    try:
        from . import tui
    except ImportError as exc:
        raise RuntimeError("Install Python with curses support or use View.") from exc
    return tui


def run(view, *, state=None, options=None):
    """Run a component page, or a session supplied by another host."""
    host = _host()
    if options is None:
        options = getattr(getattr(view, "view", view), "__hug_terminal__", None)
    session = ui.session(view, state=state) if callable(view) else view

    def display(window):
        terminal = View(session, options, ascii_only=bool(os.getenv("HUG_ASCII")))
        try:
            return host._components(host.Screen(window), terminal)
        finally:
            terminal.close()

    try:
        return host._terminal(display)
    finally:
        session.close()


def form(function):
    """Edit local scalar fields and submit explicitly. Never auto-repeat a call."""
    from hug_core.binding import Binding

    host = _host()
    binding = Binding(function)
    draft = {}

    class Form:
        title = function.__name__
        refreshable = False

        def render(self, screen):
            for name, spec in binding.schema["properties"].items():
                value = draft.get(name, spec.get("default", ""))
                screen.button(f"{name}: {value}", self.edit, screen, name, str(value))
            screen.button("Submit", self.submit, screen)
            screen.button("Quit", screen.stop)

        def edit(self, screen, name, value):
            if binding.types[name] is bool:
                draft[name] = "false" if value.lower() == "true" else "true"
            else:
                entered = screen.ask(name, value)
                if entered is not None:
                    draft[name] = entered

        def submit(self, screen):
            from contextlib import redirect_stdout

            from hug_core.wire import execute

            with open(os.devnull, "w") as quiet, redirect_stdout(quiet):
                _, result = execute(binding, draft, lambda: True, text=True)
            screen.message = str(result)

        def key(self, screen, key):
            if key == "q":
                screen.stop()

        def tick(self, screen):
            pass

    return host._terminal(lambda window: host.Screen(window).loop(Form()))
