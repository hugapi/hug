"""Small terminal helpers for synchronous command interactions."""

import os
import sys
from contextvars import ContextVar
from io import BufferedIOBase
from pathlib import Path
from typing import TypeVar, overload

_command_name: ContextVar[str | None] = ContextVar("hug_command_name", default=None)
_env_prefix: ContextVar[str | None] = ContextVar("hug_env_prefix", default=None)
_input_enabled = ContextVar("hug_console_input", default=True)
_echo_prompts = ContextVar("hug_echo_prompts", default=False)
_color_streams = ContextVar("hug_color_streams", default=())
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

_T = TypeVar("_T")


class CommandContext:
    """One level of a CLI invocation, with optional application state.

    The root has no name or parent. Other names are canonical path segments.
    Keep access decisions in explicit command requirements and providers.
    """

    __slots__ = ("_name", "_parent", "obj")

    def __init__(self, name: str | None, parent: "CommandContext | None" = None):
        self._name = name
        self._parent = parent
        self.obj: object | None = None

    @property
    def name(self) -> str | None:
        return self._name

    @property
    def parent(self) -> "CommandContext | None":
        return self._parent

    @property
    def root(self) -> "CommandContext":
        node = self
        while node.parent is not None:
            node = node.parent
        return node

    def find_object(self, cls: type[_T]) -> _T | None:
        """Find the nearest object of the requested type, starting here."""
        node: CommandContext | None = self
        while node is not None:
            if node.obj is not None and isinstance(node.obj, cls):
                return node.obj
            node = node.parent
        return None


_context: ContextVar[CommandContext | None] = ContextVar(
    "hug_command_context", default=None
)


def _contexts(name: str | None) -> list[CommandContext]:
    nodes = [CommandContext(None)]
    if name:
        for part in name.split():
            nodes.append(CommandContext(part, nodes[-1]))
    return nodes


def context() -> CommandContext | None:
    """Return the current CLI setup or command context, or None outside dispatch."""
    return _context.get()


def command_name() -> str | None:
    """Return the selected command's canonical path, or None outside named dispatch."""
    return _command_name.get()


def env_prefix() -> str | None:
    """Return the active CLI command's environment prefix, if configured."""
    return _env_prefix.get()


def _diagnostic(message):
    """Quote terminal control characters in errors without altering user data."""
    return "".join(
        f"\\x{ord(char):02x}"
        if ord(char) < 32 or 127 <= ord(char) <= 159
        else f"\\u{ord(char):04x}"
        if char in ("\u2028", "\u2029")
        else char
        for char in str(message)
    )


class Exit(SystemExit):
    """Stop a command with an explicit process status and no diagnostic."""

    def __init__(self, code: int = 0):
        if type(code) is not int or not 0 <= code <= 255:
            raise ValueError("Use an exit code from 0 to 255.")
        super().__init__(code)


class CommandError(Exception):
    """An intentional, public diagnostic. A check may supply a public input hint."""

    hint: str | None = None

    def __init__(self, *args, hint: str | None = None):
        if hint is not None and (type(hint) is not str or not hint.strip()):
            raise TypeError("Use a nonempty public input hint.")
        super().__init__(*args)
        self.hint = hint


class MissingParameter(CommandError):
    """Reject a missing input in a command check without exposing its value."""


class Abort(CommandError):
    """Stop a command with status 1 and the standard cancellation message."""

    def __init__(self):
        super().__init__("Aborted!")


def progressbar(*args, **kwargs):
    """Return Click's progress bar, loading optional Click only on use.

    Use ``with progressbar(items, label="Processing") as bar:`` and iterate
    over ``bar``, or supply ``length=total`` and call ``bar.update(count)``.
    Click accepts all arguments directly and writes to stdout by default.
    """
    try:
        from click import progressbar as click_progressbar
    except ModuleNotFoundError as exc:
        if exc.name != "click":
            raise
        raise CommandError(
            'Install Click for progress bars with python -m pip install "click>=8,<9".'
        ) from None
    return click_progressbar(*args, **kwargs)


def _color_code(color, offset):
    if type(color) is str:
        if color == "reset":
            return str(39 + offset)
        name = color.removeprefix("bright_")
        if name in _COLORS:
            return str(_COLORS[name] + offset + (60 if name != color else 0))
    if type(color) is int and 0 <= color <= 255:
        return f"{38 + offset};5;{color}"
    if type(color) in (list, tuple) and len(color) == 3:
        red, green, blue = color
        if all(type(c) is int and 0 <= c <= 255 for c in (red, green, blue)):
            return f"{38 + offset};2;{red};{green};{blue}"
    raise TypeError("Unknown color. Use a name, 0 through 255, or three RGB bytes.")


def style(
    message,
    *,
    fg=None,
    bg=None,
    bold=None,
    dim=None,
    italic=None,
    underline=None,
    blink=None,
    reverse=None,
    strikethrough=None,
    overline=None,
    reset=True,
) -> str:
    """Build explicit ANSI text without writing it. Use echo for automatic color."""
    if type(reset) is not bool:
        raise TypeError("Use a boolean reset setting.")
    codes = []
    if fg is not None:
        codes.append(_color_code(fg, 0))
    if bg is not None:
        codes.append(_color_code(bg, 10))
    for flag, enable, disable in (
        (bold, 1, 22),
        (dim, 2, 22),
        (italic, 3, 23),
        (underline, 4, 24),
        (blink, 5, 25),
        (reverse, 7, 27),
        (strikethrough, 9, 29),
        (overline, 53, 55),
    ):
        if flag is not None:
            if type(flag) is not bool:
                raise TypeError("Use booleans or None for style flags.")
            codes.append(str(enable if flag else disable))
    prefix = "".join(f"\033[{code}m" for code in codes)
    return prefix + str(message) + ("\033[0m" if reset else "")


def echo(
    message="",
    *,
    file=None,
    err=False,
    fg=None,
    bg=None,
    bold=False,
    nl=True,
    color: bool | None = None,
):
    """Write and flush one message. Override automatic styling with color=True or False.

    Buffered binary streams receive UTF-8 text. Bytes pass through unchanged.
    """
    stream = file if file is not None else sys.stderr if err else sys.stdout
    if stream is None:
        return
    if type(bold) is not bool:
        raise TypeError("Use a boolean bold setting.")
    if color is not None and type(color) is not bool:
        raise TypeError("Use a boolean or None for color.")
    styled = fg is not None or bg is not None or bold
    if isinstance(message, bytes):
        if styled:
            raise ValueError("Use text for colored output.")
        stream.flush()
        binary = getattr(stream, "buffer", stream)
        if message or nl:
            binary.write(message + (b"\n" if nl else b""))
            binary.flush()
        return
    if not nl and isinstance(message, str) and not message:
        stream.flush()
        return
    if styled:
        codes = ["1"] if bold else []
        for shade, offset in ((fg, 0), (bg, 10)):
            if shade is not None:
                try:
                    codes.append(_color_code(shade, offset))
                except TypeError:
                    raise ValueError("Unknown terminal color.") from None
        if color or (
            color is None
            and (
                stream.isatty()
                or (
                    (stream is sys.stdout or stream is sys.stderr)
                    and type(stream).__module__ == "ipykernel.iostream"
                )
                or any(stream is captured for captured in _color_streams.get())
            )
            and "NO_COLOR" not in os.environ
            and os.getenv("TERM") != "dumb"
        ):
            message = f"\033[{';'.join(codes)}m{message}\033[0m"
    if color is False and isinstance(message, str) and "\033[" in message:
        import re

        message = re.sub(r"\033\[[0-9;]*m", "", message)
    if isinstance(stream, BufferedIOBase):
        stream.write(str(message).encode("utf-8") + (b"\n" if nl else b""))
        stream.flush()
        return
    print(message, file=stream, end="\n" if nl else "", flush=True)


def _answer(*, err=True, hidden=False):
    answer = input()
    if not hidden and _echo_prompts.get():
        echo(_diagnostic(answer), err=err)
    return answer


def _read(label, err):
    if not _input_enabled.get():
        raise CommandError("Input disabled. Supply the value explicitly.")
    echo(label + ": ", err=err, nl=False)
    try:
        return _answer(err=err)
    except EOFError:
        raise CommandError("Input ended before the prompt was answered.") from None


@overload
def prompt(label: str, default: None = None, *, choices=(), err=True) -> str: ...


@overload
def prompt(label: str, default: _T, *, choices=(), err=True) -> _T: ...


def prompt(label: str, default=None, *, choices=(), err=True):
    """Read a word or keep a Python default. Never construct arbitrary classes."""
    choices = tuple(choices)
    kind = str if default is None else type(default)
    if choices and kind is not str:
        raise TypeError("Use choices with a string default.")
    if choices and default is not None and default not in choices:
        raise ValueError("Choose a default from the available choices.")
    if choices:
        label += " (" + ", ".join(choices) + ")"
    if default is not None:
        if kind is str or kind is int or kind is float or kind is bool:
            label += f" [{default}]"
        else:
            label += " [Enter to keep default]"
    while True:
        answer = _read(label, err)
        if not answer and default is not None:
            return default
        if answer and kind is not str:
            try:
                if kind is int:
                    return int(answer)
                if kind is float:
                    from math import isfinite

                    number = float(answer)
                    if isfinite(number):
                        return number
                if kind is bool:
                    from . import _native

                    return _native.command_boolean(answer)
            except ValueError:
                pass
            name = _diagnostic(type.__getattribute__(kind, "__name__"))
            echo(f"Input is not a valid {name}. Try again.", err=err)
            continue
        if answer and (not choices or answer in choices):
            return answer
        echo(
            "That is not one of the listed choices. Try again."
            if choices
            else "Enter a value.",
            err=err,
        )


def confirm(label: str, *, default: bool = False, abort: bool = False) -> bool:
    """Ask a yes/no question. With abort=True a negative answer stops the command."""
    if type(default) is not bool or type(abort) is not bool:
        raise TypeError("Use boolean default and abort settings.")
    question = label + (" [Y/n]" if default else " [y/N]")
    while True:
        answer = _read(question, True)
        if not answer:
            accepted = default
        elif answer.strip().lower() in ("yes", "y"):
            accepted = True
        elif answer.strip().lower() in ("no", "n"):
            accepted = False
        else:
            echo("Enter yes or no.", err=True)
            continue
        if abort and not accepted:
            raise Abort()
        return accepted


def config_dir(name: str, *, roaming: bool = True, force_posix: bool = False) -> str:
    """Return the user's configuration directory name for an application without creating it."""
    if (
        not isinstance(name, str)
        or not name.strip()
        or name != name.strip()
        or name.endswith(".")
        or any(c in name for c in "/\\:\0")
        or any(ord(c) < 32 for c in name)
        or (
            sys.platform == "win32"
            and (
                os.path.isreserved(name)
                if hasattr(os.path, "isreserved")
                else Path(name).is_reserved()
            )
        )
    ):
        raise ValueError("Use a single application name without path components.")
    slug = name.lower().replace(" ", "-")
    if force_posix:
        return os.path.expanduser("~/." + slug)
    if sys.platform == "win32":
        root = os.getenv("APPDATA" if roaming else "LOCALAPPDATA")
        if root and Path(root).is_absolute():
            return os.path.join(root, name)
        return os.path.join(os.path.expanduser("~"), name)
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~/Library/Application Support"), name)
    root = os.getenv("XDG_CONFIG_HOME")
    if root and Path(root).is_absolute():
        return os.path.join(root, slug)
    return os.path.join(os.path.expanduser("~/.config"), slug)
