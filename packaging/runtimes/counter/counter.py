"""A console script that also exports an ordinary business function."""

from hug_cli import Command


def count(value: int = 3) -> int:
    return value * 2


def show(value: int = 3):
    print(count(value))


main = Command(show).main
