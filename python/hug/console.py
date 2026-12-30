"""Small terminal helpers for synchronous command interactions."""

import os
import sys
from contextvars import ContextVar

_input_enabled = ContextVar("hug_console_input", default=True)
_COLORS = {
    "black": 30,
    "red": 31,
    "green": 32,
    "yellow": 33,
    "blue": 34,
    "magenta": 35,
    "cyan": 36,
    "white": 37,
}


class Exit(SystemExit):
    """Stop a command with an explicit process status and no diagnostic."""

    def __init__(self, code: int = 0):
        if type(code) is not int or not 0 <= code <= 255:
            raise ValueError("Use an exit code from 0 to 255.")
        super().__init__(code)


class CommandError(Exception):
    """An intentional, public diagnostic for a failed command."""


def echo(message="", *, err=False, fg=None, nl=True):
    """Write to the current output or error stream, coloring terminals only."""
    stream = sys.stderr if err else sys.stdout
    if stream is None:
        return
    if fg is not None:
        if fg not in _COLORS:
            raise ValueError("Unknown terminal color.")
        if (
            stream.isatty()
            and "NO_COLOR" not in os.environ
            and os.getenv("TERM") != "dumb"
        ):
            message = f"\033[{_COLORS[fg]}m{message}\033[0m"
    print(message, file=stream, end="\n" if nl else "", flush=True)


def prompt(label: str, *, default: str | None = None, choices=(), err=True) -> str:
    """Ask for text on stdin. Prompts default to stderr."""
    choices = tuple(choices)
    if choices and default is not None and default not in choices:
        raise ValueError("Choose a default from the available choices.")
    if not _input_enabled.get():
        raise CommandError("Input disabled. Supply the value explicitly.")
    if choices:
        label += " (" + ", ".join(choices) + ")"
    if default is not None:
        label += f" [{default}]"
    while True:
        echo(label + ": ", err=err, nl=False)
        try:
            answer = input()
        except EOFError:
            raise CommandError("Input ended before the prompt was answered.") from None
        if not answer and default is not None:
            return default
        if answer and (not choices or answer in choices):
            return answer
        echo("Choose a listed value." if choices else "Enter a value.", err=True)


def confirm(label: str, *, default: bool = False) -> bool:
    """Ask a yes/no question. An explicit empty line accepts the default."""
    while True:
        answer = (
            prompt(label + " (yes/no)", default="y" if default else "n").strip().lower()
        )
        if answer in ("yes", "y"):
            return True
        if answer in ("no", "n"):
            return False
        echo("Enter yes or no.", err=True)
