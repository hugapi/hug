import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, TypeAlias

_ScalarField: TypeAlias = tuple[str, str, list[str], Any, bool, bool, bool]
_Field: TypeAlias = tuple[
    str, str, list[str] | list[_ScalarField], Any, bool, bool, bool
]
_Handler: TypeAlias = tuple[Callable[..., Any], str, str, list[_Field]]
_DesktopValues: TypeAlias = dict[str, str | list[str] | list[dict[str, str]] | bytes]

def project_name(surface: str, parts: list[str], label: str, mode: str) -> str: ...
def development_report(path: Path, text: str) -> str: ...
def composition_review(path: Path, text: str) -> str: ...
def project_sources(root: Path, exclude: list[str], depth: int | None) -> str: ...
def project_script(path: Path) -> str: ...

class ScalarRule:
    def __init__(self, scalar: str, limits: str) -> None: ...
    def accepts(self, value: float | str) -> bool: ...
    def requirement(self) -> str: ...
    def schema(self) -> str: ...

class WebSocketPath:
    def __init__(self, path: str, fields: list[_ScalarField]) -> None: ...
    def __call__(self, path: str) -> dict[str, Any] | None: ...

class PlanError(ValueError): ...
class _BusyRefusal(Exception): ...
class _IncompleteLibraryResult(Exception): ...
class _LibraryChanged(Exception): ...

PROTOCOL: str
MAX_ITEMS: int
MAX_ROWS: int

def page_address(pattern: str, handler: _Handler, values: dict[str, Any]) -> str: ...
def check_route(path: str, kind: str, handler: _Handler | None) -> None: ...
def route_conflict(path: str, kind: str, previous: str, previous_kind: str) -> bool: ...
def version() -> str: ...

if sys.platform != "win32":
    def reserve(authority: str, path: Path) -> object: ...

def prepare_dev(port: int) -> None: ...
def cancelled() -> bool: ...
def fixture_page(handler: _Handler) -> Callable[[str | None], tuple[int, str]]: ...
def prepare_form(handler: _Handler, settings: str | None = None) -> object: ...

class _DesktopImages(Protocol):
    def check(self, path: str) -> None: ...
    def read(self, path: str) -> bytes | None: ...

def desktop_images(
    mounts: list[tuple[str, str]], routes: list[str]
) -> _DesktopImages: ...

class _DesktopForm(Protocol):
    def submit(
        self, values: _DesktopValues, *, validate_only: bool = False
    ) -> dict[str, Any]: ...

def desktop_form(handler: _Handler) -> _DesktopForm: ...
def desktop_submit(
    prepared: object, values: _DesktopValues, *, validate_only: bool = False
) -> dict[str, Any]: ...
def check_plan(handler: _Handler, cli: bool) -> str | None: ...
def openapi_operation(
    handler: _Handler, method: str, path: str, result: str, timeout_ms: int | None
) -> str: ...
def invoke_json(handler: _Handler, body: str) -> str: ...

class _Router(Protocol):
    def close(self) -> None: ...
    def dispatch(
        self,
        method: str,
        target: str,
        headers: list[tuple[str, str]],
        body: bytes,
        send: Any = None,
        context: Any = None,
        caller_thread: bool = False,
    ) -> tuple[int, list[tuple[str, str]], bytes, bool, str | None]: ...
    def request(
        self, method: str, target: str, headers: list[tuple[str, str]], body: bytes
    ) -> tuple[int, list[tuple[str, str]], bytes]: ...

def fixture_routes(
    routes: list[tuple[Any, ...]],
    site: object | None = None,
    assets: list[tuple[str, str]] | None = None,
    *,
    defer_cleanup: bool = False,
) -> _Router: ...
def fixture_http(handler: _Handler, body: str) -> tuple[int, str, str]: ...
def fixture_ui(
    handler: _Handler, settings: str | None = None
) -> Callable[[str | None], tuple[int, str]]: ...
def presentation_source(source: Path) -> bytes | None: ...
def presentation(source: Path, name: str, fields: list[str]) -> str: ...
def completion_script(
    shell: str,
    program: str,
    manifest: str,
    *,
    extensions: bool = False,
    trace: bool = False,
) -> str | None: ...
def check_display_args(
    handler: _Handler,
    args: list[str],
    positionals: list[tuple[str, str | None]],
    help: bool,
) -> str | None: ...
def command_boolean(word: str) -> bool: ...
def run_command(
    handler: _Handler,
    args: list[str],
    json: bool,
    positionals: list[tuple[str, str | None]] | None = None,
    defaults: Callable[[list[str]], dict[str, Any]] | None = None,
    spellings: dict[str, str] | None = None,
    *,
    show_extra: bool = False,
    env_hints: dict[str, tuple[str, ...]] | None = None,
    choice_hints: dict[str, tuple[str, ...]] | None = None,
    widths: dict[str, int] | None = None,
) -> tuple[int, str]: ...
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
    source: str | None = None,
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
    browser: tuple[bool, str],
    marker: str | None = None,
    pwa: tuple[str, str, str, bool] | None = None,
) -> None: ...
def serve_websockets(routes: list, sockets: dict[str, Callable]) -> None: ...
