"""How far a call is, and whether its caller still wants it.

A function says it once. A terminal shows it, an MCP client hears it and a queue
keeps it. Without anyone to tell, it costs next to nothing.
"""

from contextlib import contextmanager
from contextvars import ContextVar

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator
    from typing import TypeVar, overload

    _T = TypeVar("_T")


class Progress:
    """A fraction from 0 to 1, with words for a person."""

    __slots__ = ("fraction", "message")

    def __init__(self, fraction: float, message: str) -> None:
        self.fraction, self.message = fraction, message

    def __eq__(self, other: object) -> bool:
        return type(other) is Progress and (
            (self.fraction, self.message) == (other.fraction, other.message)
        )

    def __hash__(self) -> int:
        return hash((self.fraction, self.message))

    def __repr__(self) -> str:
        return f"Progress({self.fraction!r}, {self.message!r})"


def _never() -> bool:
    return False


_sink: "ContextVar[Callable[[Progress], None] | None]" = ContextVar(
    "progress", default=None
)
_cancel: "ContextVar[Callable[[], bool]]" = ContextVar("cancel", default=_never)


@contextmanager
def execution(
    report: "Callable[[Progress], None]", cancelled: "Callable[[], bool]" = _never
) -> "Iterator[None]":
    """An interface runs a call in this. cancelled says that nobody wants it now."""
    sink, cancel = _sink.set(report), _cancel.set(cancelled)
    try:
        yield
    finally:
        _cancel.reset(cancel)
        _sink.reset(sink)


def check_cancelled() -> None:
    """Raise CancelledError once the caller has left."""
    if _cancel.get()():
        # The module takes five times as long to import as the rest of this.
        from concurrent.futures import CancelledError

        raise CancelledError()


if TYPE_CHECKING:

    @overload
    def progress(value: float, message: str = "") -> None: ...
    @overload
    def progress(value: Iterable[_T], message: str = "") -> Iterator[_T]: ...


def progress(value, message=""):  # type: ignore[no-untyped-def]
    """Say how far the call is, as a fraction, or count the items of an iterable.

    for item in hug.progress(items) reports after each one. An iterable without
    a length reports only its end. A call that was cancelled stops here.
    """
    check_cancelled()
    fraction = isinstance(value, (float, int))
    if not isinstance(message, str) or (fraction and not 0 <= value <= 1):
        raise ValueError("Expected a fraction in [0, 1] and text")
    if not fraction:
        return _counted(value, message)
    if sink := _sink.get():
        sink(Progress(float(value), message))
    return None


def _counted(items, message):
    check_cancelled()
    total = len(items) if hasattr(items, "__len__") else None
    check_cancelled()
    source = iter(items)
    completed = 0
    while True:
        # Advancing a lazy source may start work before it yields an item.
        check_cancelled()
        try:
            item = next(source)
        except StopIteration:
            check_cancelled()
            if not total:
                progress(1, message)
            return
        check_cancelled()
        yield item
        if total:
            completed += 1
            progress(completed / total, message)
