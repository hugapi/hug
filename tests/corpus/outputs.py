"""Results with a meaning that each interface has to present somehow."""

from dataclasses import dataclass

import hug

CALLS = []


@dataclass
class Chore:
    """One line of a household list."""

    name: str
    minutes: int


def chores() -> list[Chore]:
    """List the open chores."""
    CALLS.append("chores")
    return [Chore("Dishes", 10), Chore("Laundry", 45)]


def page() -> hug.Page[Chore]:
    """Return the first chores and where to continue."""
    CALLS.append("page")
    return hug.Page([Chore("Dishes", 10)], next_cursor="more")


def summary():
    """Explain the list in a heading and a sentence."""
    CALLS.append("summary")
    return hug.column(hug.heading("Chores"), hug.text("Dishes are next."))


def board():
    """Show the chores as a table."""
    CALLS.append("board")
    return hug.table(chores)


def panel():
    """Show the next chore on an interactive surface."""
    CALLS.append("panel")
    return hug.ui.display("Dishes are next.")
