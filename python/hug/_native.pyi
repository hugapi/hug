import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias

_Field: TypeAlias = tuple[str, str, list[str], Any, bool, bool, bool]
_Handler: TypeAlias = tuple[Callable[..., Any], str, str, list[_Field]]

class PlanError(ValueError): ...
class _BusyRefusal(Exception): ...

PROTOCOL: str

def check_route(path: str, kind: str, handler: _Handler | None) -> None: ...
def route_overlap(path: str, previous: str, mount: bool) -> bool: ...
def version() -> str: ...

if sys.platform != "win32":
    def reserve(authority: str, path: Path) -> object: ...

def prepare_dev(port: int) -> None: ...
def cancelled() -> bool: ...
def prepare_form(handler: _Handler) -> object: ...
def check_plan(handler: _Handler, cli: bool) -> str | None: ...
def openapi_operation(
    handler: _Handler, method: str, path: str, result: str, timeout_ms: int | None
) -> str: ...
def fixture_http(handler: _Handler, body: str) -> tuple[int, str, str]: ...
def fixture_ui(handler: _Handler) -> Callable[[str | None], tuple[int, str]]: ...
def presentation(source: Path, name: str, fields: list[str]) -> str: ...
def execute(
    action: str,
    handler: _Handler,
    args: list[str],
    json: bool,
    settings: str | None,
    visible_defaults: list[str],
) -> int: ...
def profiler(path: Path | None) -> object: ...
def prepare_site(
    pages: list[str],
    navigation: tuple[tuple[str, str], ...],
    accent: str | None,
    font: str | None,
    spacing: str | None,
) -> object: ...
def dev(
    routes: list[
        tuple[
            str,
            str,
            _Handler,
            int | None,
            str | None,
            str | None,
            Callable[[str | None], str] | None,
        ]
    ],
    assets: list[tuple[str, str]],
    profile: object | None,
    proxy: object | None,
    site: object | None,
) -> None: ...
