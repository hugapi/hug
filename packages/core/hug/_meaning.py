"""Content shared by interfaces. Its text never needs a page or a callback."""

from collections.abc import Callable
from dataclasses import dataclass
from types import FunctionType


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
