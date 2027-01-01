"""Content shared by interfaces. Its text never needs a page or a callback."""

from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass
from types import FunctionType
from typing import Generic, TypeVar, get_args, get_origin


class _Content:
    __slots__ = ()

    def __str__(self) -> str:
        raise NotImplementedError


def plain(value):
    """Only Hug content has a fallback. Leave other results to their contract."""
    return str(value) if isinstance(value, _Content) else value


@dataclass(frozen=True, slots=True)
class _Text(_Content):
    kind: str
    value: str
    level: int | None = None

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class _Image(_Content):
    path: str
    alt: str

    def __str__(self) -> str:
        return self.alt


def image(path: str, *, alt: str) -> _Image:
    """Show a mounted image. Use alt="" only for a decorative image."""
    if type(path) is not str:
        raise TypeError("Use a local URL under a hug.assets mount.")
    if type(alt) is not str or (alt and (not alt.strip() or not alt.isprintable())):
        raise ValueError('Describe the image on one line or use alt="" for decoration.')
    return _Image(path, alt)


@dataclass(frozen=True, slots=True)
class _Link(_Content):
    label: str
    path: str | Callable
    arguments: tuple[tuple[str, object], ...] = ()

    def __str__(self) -> str:
        return f"{self.label} ({self.path})" if type(self.path) is str else self.label


def link(label: str, path: str | Callable, /, **arguments: object) -> _Link:
    """Link to a fixed path or a registered page function with named path values."""
    if type(label) is not str or not label.strip() or not label.isprintable():
        raise ValueError("Give the link a visible, single-line label.")
    if type(path) is FunctionType:
        if any(
            type(value) not in (str, int, bool, float) for value in arguments.values()
        ):
            raise TypeError("Use plain scalar path values in a page link.")
        return _Link(label, path, tuple(arguments.items()))
    if type(path) is not str or arguments:
        raise TypeError(
            "Use a fixed path or a registered page function with path values."
        )
    return _Link(label, path)


def heading(text: str, *, level: int = 1) -> _Text:
    """Name the page or a nested section using its document heading level."""
    if type(level) is not int or not 1 <= level <= 6:
        raise ValueError("Use an integer heading level from 1 to 6")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Use a nonempty heading")
    return _Text("heading", text, level)


def text(value: str) -> _Text:
    """Describe literal text to be escaped by the renderer."""
    if not isinstance(value, str):
        raise TypeError("Expected a string for text")
    return _Text("text", value)


@dataclass(frozen=True, slots=True, kw_only=True)
class File:
    """Receive one file as bytes in a standalone hug ui or hug web form.

    Set max_bytes explicitly. The optional accept hint guides the browser's
    picker. Validate the contents in Python before using them.
    """

    max_bytes: int
    accept: str | None = None

    def __post_init__(self) -> None:
        if type(self.max_bytes) is not int or not 1 <= self.max_bytes <= 49_152:
            raise ValueError("Set max_bytes to an integer from 1 to 49_152.")
        if self.accept is not None:
            import re

            if (
                type(self.accept) is not str
                or len(self.accept) > 127
                or not re.fullmatch("[a-z0-9]+/[a-z0-9]+", self.accept)
            ):
                raise ValueError(
                    "Use one lowercase MIME type such as image/png for accept."
                )


T = TypeVar("T")
U = TypeVar("U")


@dataclass(frozen=True, slots=True)
class Page(Generic[T]):
    """One bounded read and an opaque continuation for the next read."""

    items: Sequence[T]
    next_cursor: str | None = None

    def map(self, project: Callable[[T], U]) -> "Page[U]":
        """Transform this page in order and keep its continuation. No further reads."""
        return Page(tuple(map(project, self.items)), self.next_cursor)

    def __post_init__(self) -> None:
        if not isinstance(self.items, Sequence) or isinstance(self.items, (str, bytes)):
            raise TypeError("Page items must be a bounded sequence")
        object.__setattr__(self, "items", tuple(self.items))
        if self.next_cursor is not None and (
            not isinstance(self.next_cursor, str) or not self.next_cursor
        ):
            raise ValueError("next_cursor must be nonempty text or None")


@dataclass(frozen=True, slots=True)
class ServerSentEvent(Generic[T]):
    """Publish projected JSON with optional public SSE fields. Retry is in ms."""

    data: T
    event: str | None = None
    id: str | None = None
    retry: int | None = None


def item_type(annotation):
    args = get_args(annotation)
    if get_origin(annotation) not in (Iterator, AsyncIterator) or len(args) != 1:
        raise TypeError("Declare Iterator[T] or AsyncIterator[T] for a stream.")
    return args[0]
