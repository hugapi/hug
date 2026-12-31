from typing import Protocol

from hug import ui

class Change(Protocol):
    def __call__(self, *, level: int) -> None: ...

def meter(level: int, change: Change, *, key: str) -> ui.Node: ...
