from collections.abc import Callable
from typing import Any

def version() -> str: ...
def execute(
    action: str,
    function: Callable[..., Any],
    name: str,
    doc: str,
    fields: list[tuple[str, str, list[str], Any, bool]],
    args: list[str],
) -> int: ...
