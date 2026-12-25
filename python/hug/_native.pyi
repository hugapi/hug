from collections.abc import Callable
from typing import Any, TypeAlias

_Field: TypeAlias = tuple[str, str, list[str], Any, bool]
_Handler: TypeAlias = tuple[Callable[..., Any], str, str, list[_Field]]

def version() -> str: ...
def execute(action: str, handler: _Handler, args: list[str], json: bool) -> int: ...
def dev(
    routes: list[tuple[str, str, _Handler]], assets: list[tuple[str, str]]
) -> None: ...
