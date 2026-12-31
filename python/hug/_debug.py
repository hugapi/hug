"""Opt-in script diagnostics. Never give a renderer a live exception or frame."""

import linecache
import sys
from traceback import walk_tb

from ._signatures import _hide_default
from .console import _diagnostic


def _scalar(value):
    kind = type(value)
    if kind is str:
        return value.isprintable()
    if kind is int:
        return value.bit_length() <= 1024
    return value is None or kind is bool or kind is float


def _location(frame, number, *, include_source=True, context=0):
    code = frame.f_code
    path = code.co_filename
    yield _diagnostic(f'  File "{path}", line {number}, in {code.co_name}'), "cyan"
    if not include_source:
        return
    if context:
        for index in range(max(code.co_firstlineno + 1, number - context), number):
            line = linecache.getline(path, index).rstrip()
            if line:
                yield f"    {index:>6}   | " + _diagnostic(line), "dim"
    source = linecache.getline(path, number).strip()
    if source:
        prefix = f"    {number:>6} > | " if context else "    "
        yield prefix + _diagnostic(source), "bold"


def _lines(command, exc, show, full, context):
    # Ignore chained exceptions. Only the first handler invocation
    # owns the allowlist, even if it recurses or a helper reuses a parameter name.
    entered = False
    for frame, number in walk_tb(BaseException.__traceback__.__get__(exc)):
        if (
            not entered
            and frame.f_code is command.__code__
            and frame.f_globals is command.__globals__
        ):
            entered = True
            yield from _location(frame, number, context=context)
            for name in show:
                if _hide_default(name):
                    continue
                value = frame.f_locals.get(name, object())
                if _scalar(value):
                    yield f"      {name} = {value!r}", "green"
        elif entered and frame.f_globals.get("__package__") != __package__:
            yield from _location(frame, number)
        elif full:
            yield from _location(frame, number, include_source=False)

    # Exception formatting itself can call arbitrary __str__ or __repr__.
    label = type.__dict__["__name__"].__get__(type(exc))
    args = BaseException.args.__get__(exc)
    if len(args) == 1 and type(args[0]) is str:
        label += ": " + args[0]
    yield _diagnostic(label), "bold red"


def render(command, exc, *, show: tuple[str, ...], full: bool, context: int = 0):
    """Print the selected handler's failure to stderr without installing a hook."""
    if sys.stderr is None:
        return
    try:
        from rich.console import Console
    except ImportError:
        console = None
    else:
        console = Console(file=sys.stderr, markup=False, highlight=False, emoji=False)

    def write(line, style):
        if console is None:
            print(line, file=sys.stderr)
        else:
            console.print(line, style=style)

    if console is None:
        print("Traceback (most recent call last):", file=sys.stderr)
    else:
        console.rule("Traceback (most recent call last)", style="bold red")
    if full:
        # The script calls hug.debug, which calls render directly.
        caller = sys._getframe(2)
        for line, style in _location(caller, caller.f_lineno):
            write(line, style)
    for line, style in _lines(command, exc, show, full, context):
        write(line, style)
