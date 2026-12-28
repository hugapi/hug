"""Record authored interfaces in the declaring module, leaving functions alone."""

import inspect
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType, ModuleType
from typing import Any, Literal, TypeVar

_F = TypeVar("_F", bound=Callable)
_Output = Literal["json"] | Callable[[Any], str | Awaitable[str]] | None
_Defaults = Mapping[str, str | int | float | bool | None]
_Include = list[str] | tuple[str, ...]
_METHODS = {
    "page": ("GET", "POST"),
    "cli": ("CLI",),
    "get": ("GET",),
    "stream": ("GET",),
    "post": ("POST",),
    "ui": ("GET", "POST"),
}


@dataclass(frozen=True, slots=True)
class Registration:
    kind: str
    name: str
    function: Callable = field(repr=False)
    include: tuple[str, ...] | None
    defaults: _Defaults = field(repr=False)
    output: _Output = field(repr=False)
    line: int
    template: str | None = None
    module_file: str | None = None
    provide: Mapping[str, Callable] = field(default_factory=dict, repr=False)
    timeout_ms: int | None = None
    title: str | None = None
    button: str | None = None

    @property
    def cli_output(self) -> str:
        if callable(self.output):
            return "custom"
        return "json" if self.output is not None else "auto"


class _RouteError(ValueError):
    """A route declaration could not bind its parameters."""


class _RegistrationConflict(ValueError):
    """Keep registration locations separate from the local exception message."""

    def __init__(self, message, filename, first, second, method=None):
        super().__init__(message)
        self.filename = filename
        self.first = first
        self.second = second
        self.method = method


def bindings(module: ModuleType) -> tuple[Registration, ...]:
    """Return a snapshot without triggering module-level attribute hooks."""
    return tuple(vars(module).get("__hug_bindings__", ()))


def _selection(include):
    if include is None:
        return None
    if not isinstance(include, (list, tuple)):
        raise TypeError("Use a list or tuple of public field names for include.")
    if any(type(key) is not str or not key or key.startswith("_") for key in include):
        raise ValueError("Only public field names are allowed in include.")
    if len(set(include)) != len(include):
        raise ValueError("Remove duplicate fields from include.")
    return tuple(include)


def _register(
    kind,
    name,
    *,
    defaults=None,
    output=None,
    include=None,
    template=None,
    provide=None,
    timeout_ms=None,
    title=None,
    button=None,
):
    if timeout_ms is not None and (
        type(timeout_ms) is not int or not 1 <= timeout_ms <= 2_147_483_647
    ):
        raise ValueError("Use an integer from 1 to 2147483647 or None for timeout_ms.")
    providers = dict(provide or {})
    if any(
        not isinstance(key, str) or not key.startswith("_") or not callable(fn)
        for key, fn in providers.items()
    ):
        raise ValueError("Bind providers to private parameters such as _actor.")
    selection = _selection(include)
    if kind != "cli" and (not isinstance(name, str) or not name.startswith("/")):
        raise ValueError("A route path must start with '/'.")
    if output is str:
        pass  # str accepts one argument but has no inspectable signature.
    elif callable(output):
        try:
            inspect.signature(output).bind(object())
        except (TypeError, ValueError):
            raise ValueError(
                "Use a CLI formatter that accepts one public result."
            ) from None
    elif output is not None and (type(output) is not str or output != "json"):
        raise ValueError("Use output='json', pass a formatter or omit output.")
    if defaults is not None and not isinstance(defaults, Mapping):
        raise ValueError("Use a mapping for CLI defaults.")
    values = {} if defaults is None else dict(defaults)
    for key, value in values.items():
        if type(key) is not str or (
            value is not None and type(value) not in (str, int, float, bool)
        ):
            raise ValueError("Use parameter names and scalar values for CLI defaults.")
    overrides = MappingProxyType(values)

    def attach(function: _F) -> _F:
        if not callable(function):
            raise TypeError("Register a callable.")
        label = getattr(function, "__name__", None) if name is None else name
        if not isinstance(label, str) or not label or any(c.isspace() for c in label):
            raise ValueError("Provide a nonempty command name or path without spaces.")

        # Imported functions belong to the app that binds them. Do not retain frames.
        caller = sys._getframe(1)
        line = caller.f_lineno
        entries = caller.f_globals.setdefault("__hug_bindings__", [])
        if kind != "cli" and "{" in label:
            from . import _native

            for prefix, _ in caller.f_globals.get("__hug_assets__", ()):
                if _native.route_overlap(label, prefix, True):
                    raise ValueError("A route overlaps an asset mount.")
        for previous in entries:
            if previous.name != label:
                if (
                    kind != "cli"
                    and previous.kind != "cli"
                    and ("{" in label or "{" in previous.name)
                ):
                    from . import _native

                    if _native.route_overlap(label, previous.name, False):
                        raise _RegistrationConflict(
                            f"Overlapping routes at lines {previous.line} and {line}. Use distinct paths.",
                            caller.f_code.co_filename,
                            previous.line,
                            line,
                        )
                continue
            for method in _METHODS[kind]:
                if method in _METHODS[previous.kind]:
                    raise _RegistrationConflict(
                        f"Duplicate {method} {label} at lines {previous.line} and {line}. "
                        "Give each registration a distinct name or path.",
                        caller.f_code.co_filename,
                        previous.line,
                        line,
                        method,
                    )
        entries.append(
            Registration(
                kind,
                label,
                function,
                selection,
                overrides,
                output,
                line,
                template,
                caller.f_globals.get("__file__"),
                MappingProxyType(providers),
                timeout_ms=timeout_ms,
                title=title,
                button=button,
            )
        )
        return function

    return attach


def cli(
    name: str | None = None,
    defaults: _Defaults | None = None,
    output: _Output = None,
) -> Callable[[_F], _F]:
    """Register a command. By default its name is the Python function name."""
    return _register("cli", name, defaults=defaults, output=output)


def get(
    path: str,
    include: _Include | None = None,
    *,
    provide: Mapping[str, Callable] | None = None,
    timeout_ms: int | None = None,
) -> Callable[[_F], _F]:
    """Register a GET path with optional public field selection and timeout in milliseconds."""
    return _register(
        "get", path, include=include, provide=provide, timeout_ms=timeout_ms
    )


def stream(
    path: str,
    include: _Include | None = None,
    *,
    provide: Mapping[str, Callable] | None = None,
) -> Callable[[_F], _F]:
    """Register a GET path returning one projected JSON value per line."""
    return _register("stream", path, include=include, provide=provide)


def post(
    path: str,
    include: _Include | None = None,
    *,
    provide: Mapping[str, Callable] | None = None,
    timeout_ms: int | None = None,
) -> Callable[[_F], _F]:
    """Register a POST path with optional public field selection and timeout in milliseconds."""
    return _register(
        "post", path, include=include, provide=provide, timeout_ms=timeout_ms
    )


def ui(
    path: str,
    *,
    title: str | None = None,
    button: str | None = None,
    provide: Mapping[str, Callable] | None = None,
) -> Callable[[_F], _F]:
    """Register a form. The heading and submit label apply only to this route."""
    for name, value in (("title", title), ("button", button)):
        if value is not None and (
            type(value) is not str or not value.strip() or not value.isprintable()
        ):
            raise ValueError(f"Use nonempty single-line text for {name}.")
    if provide is not None and (
        not isinstance(provide, Mapping) or (provide and set(provide) != {"_actor"})
    ):
        raise ValueError("Use a single _actor provider for a registered form.")
    return _register("ui", path, title=title, button=button, provide=provide)


def page(
    path: str,
    *,
    template: str | None = None,
    title: str | None = None,
    provide: Mapping[str, Callable] | None = None,
) -> Callable[[_F], _F]:
    """Register a page at a local path. Run the module with hug dev app.py.

    The factory can run again on submission. Keep writes in form actions.
    To share a section, call the same ordinary helper from multiple pages.

        def dispatch_note():
            return hug.text("Weekend orders ship Monday.")

        @hug.page("/")
        def quote():
            return hug.column(hug.form(calculate_shipping), dispatch_note())

    Use hug.site for navigation. Set provide on each page that needs a
    request provider. A shared section does not grant or enforce access.
    """
    if template is not None and (type(template) is not str or not template):
        raise ValueError("Expected a template name relative to templates/")
    if title is not None:
        if template is not None:
            raise ValueError("Set the title in the template itself.")
        if type(title) is not str or not title.strip() or not title.isprintable():
            raise ValueError("Use nonempty single-line text for title.")
    return _register("page", path, template=template, title=title, provide=provide)


def assets(prefix: str, *, directory: str) -> None:
    """Expose an explicit local asset directory relative to the declaring file."""
    from pathlib import Path

    namespace = sys._getframe(1).f_globals
    if not directory or any(
        not part or part.startswith(".") or ":" in part or "\\" in part
        for part in directory.split("/")
    ):
        raise ValueError("Assets need a directory relative to the application")
    root = Path(namespace["__file__"]).resolve().parent
    for part in directory.split("/"):
        root = root / part
        if root.is_symlink() or not root.is_dir():
            raise ValueError(f"Expected a local asset directory: {directory}")
    for entry in namespace.get("__hug_bindings__", ()):
        if entry.kind != "cli" and "{" in entry.name:
            from . import _native

            if _native.route_overlap(entry.name, prefix, True):
                raise ValueError("A route overlaps an asset mount.")
    namespace.setdefault("__hug_assets__", []).append((prefix, str(root)))


def pwa(
    name: str,
    *,
    short_name: str | None = None,
    theme_color: str = "#225e98",
    offline: bool = False,
) -> None:
    """Offer home-screen installation for composed HTML pages on a dedicated origin.

    The public manifest always opens /. Use a stable HTTPS address. Set
    offline=True to show a connection notice on offline launches. This
    registers a root service worker and never stores pages or queues writes.
    """
    namespace = sys._getframe(1).f_globals
    if "__hug_pwa__" in namespace:
        raise ValueError("Declare hug.pwa only once in the application module.")
    if short_name is None:
        short_name = name
    for label in (name, short_name):
        if type(label) is not str or not label.strip() or not label.isprintable():
            raise ValueError("Use nonempty single-line names for hug.pwa.")
    if (
        type(theme_color) is not str
        or len(theme_color) != 7
        or not theme_color.startswith("#")
        or any(c not in "0123456789abcdefABCDEF" for c in theme_color[1:])
    ):
        raise ValueError("Use a six-digit hex theme_color such as #225e98.")
    if type(offline) is not bool:
        raise ValueError("Use True or False for the offline notice.")
    namespace["__hug_pwa__"] = (name, short_name, theme_color, offline)


def site(
    *,
    navigation: list[tuple[str, str]] | tuple[tuple[str, str], ...] = (),
    accent: str | None = None,
    font: str | None = None,
    spacing: str | None = None,
) -> None:
    """Choose navigation and styling once in the application module.

        hug.site(
            navigation=[("Quote", "/"), ("Delivery", "/delivery")],
            accent="#225e98",
            font="system",
            spacing="comfortable",
        )

    Use the exact paths of composed hug.page routes. Every visitor sees
    the menu labels and paths. Enforce access on the destination even if
    you omit its link. Omit navigation for styling alone.

    Choose a high-contrast six-digit hex accent. Fonts are system, serif,
    serif-headings and mono. Spacing is compact, comfortable or spacious.
    For composed HTML pages, the sibling .hug.toml file can add a scoped
    [_html] table with version = 1 and css = "h1 { font-family: serif }".
    """
    namespace = sys._getframe(1).f_globals
    if "__hug_site__" in namespace:
        raise ValueError("Declare hug.site only once in the application module.")
    if type(navigation) not in (list, tuple) or any(
        type(pair) not in (list, tuple)
        or len(pair) != 2
        or any(type(item) is not str for item in pair)
        for pair in navigation
    ):
        raise ValueError("Use navigation=[('Home', '/')] with text labels and paths.")
    if any(
        value is not None and type(value) is not str
        for value in (accent, font, spacing)
    ):
        raise ValueError("Use text for site accent, font and spacing.")
    namespace["__hug_site__"] = (tuple(map(tuple, navigation)), accent, font, spacing)


def prepare_site(module: ModuleType):
    """Resolve navigation against the whole entry module, even for focused inspection."""
    if "__hug_site__" not in vars(module):
        return None
    from . import _native

    pages = [b.name for b in bindings(module) if b.kind == "page" and not b.template]
    return _native.prepare_site(
        pages, *module.__hug_site__, vars(module).get("__file__")
    )
