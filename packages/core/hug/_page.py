"""One part of a longer result, and where to continue."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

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
