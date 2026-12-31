"""Explicit terminal applications and headless component sessions."""

import os
import sys

from hug_core import InputError, require

from ._terminal_view import Canvas, Options, View, Widget, configure
from ._ui import ui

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
            try:
                screen.message = str(binding.call(draft, text=True))
            except InputError as error:
                from hug_core._errors import public_correction

                correction = public_correction(error)
                screen.message = (
                    ": ".join(correction)
                    if correction and correction[0] in binding.types
                    else "Invalid input."
                )
            except Exception:  # noqa: BLE001 - never expose private handler details
                screen.message = "Outcome unknown. Check before submitting again."

        def key(self, screen, key):
            if key == "q":
                screen.stop()

        def tick(self, screen):
            pass

    return host._terminal(lambda window: host.Screen(window).loop(Form()))
