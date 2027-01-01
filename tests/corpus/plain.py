"""Ordinary functions every interface should understand in the same way.

Loaded once per interface from source, so one registration never leaks into
another. The small packages load this file with their own names as `hug`.
"""

from typing import Annotated, Literal

import hug

CALLS = []


def scale(count: int, loud: bool = False) -> int:
    """Double a count, or triple it when loud."""
    CALLS.append("scale")
    return count * (3 if loud else 2)


def echo(*, count: int = 1, loud: bool = False, quiet: bool = True) -> str:
    """Report the values that reached Python."""
    CALLS.append("echo")
    return f"{count} {loud} {quiet}"


def far(*, start: int = 1180591620717411303424) -> str:
    """Start from a default no wire integer can hold."""
    CALLS.append("far")
    return str(start)


def greet(*, name: str, title: str | None = None) -> str:
    """Address someone by name."""
    CALLS.append("greet")
    return f"{title or 'Dear'} {name}"


def pick(*, mode: Literal["safe", "fast"] = "safe") -> str:
    """Choose from a closed list of words."""
    CALLS.append("pick")
    return mode


def grade(*, level: Literal[1, 2] = 1) -> str:
    """Choose from a closed list of numbers."""
    CALLS.append("grade")
    return str(level)


def collect(*, tag: list[str]) -> str:
    """Keep repeated values in order."""
    CALLS.append("collect")
    return "|".join(tag)


def switches(
    *,
    verbose: Annotated[bool, hug.Option(names=("-v", "--verbose"))] = False,
    check: Annotated[bool, hug.Option(negative="--skip-check")] = True,
    force: Annotated[bool, hug.Option(negative=False)] = False,
) -> str:
    """Replace the generated switch spellings."""
    CALLS.append("switches")
    return f"{verbose} {check} {force}"


def workers(
    *, jobs: Annotated[int, hug.Option(names=("-j", "--jobs"), implicit=-1)] = 1
) -> str:
    """Give an option a value for when its name stands alone."""
    CALLS.append("workers")
    return str(jobs)


def unlock(*, secret: Annotated[bool, hug.Option(names=("--secret",))] = True) -> str:
    """Keep the generated spelling of a switch whose default is hidden."""
    CALLS.append("unlock")
    return str(secret)


def confirm(*, sure: bool) -> str:
    """Ask for an explicit answer. There is no default to fall back on."""
    CALLS.append("confirm")
    return str(sure)


def weigh(*, weight: float) -> str:
    """A whole number is fine where a decimal is expected, if it stays the same."""
    CALLS.append("weigh")
    return repr(weight)
