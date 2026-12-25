"""Record authored interfaces in the declaring module, leaving functions alone."""

import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType, ModuleType
from typing import TypeVar

_F = TypeVar("_F", bound=Callable)
_Defaults = Mapping[str, str | int | float | bool | None]
_Include = list[str] | tuple[str, ...]
_METHODS = {
    "page": ("GET", "POST"),
    "cli": ("CLI",),
    "get": ("GET",),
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
    output: str | None
    line: int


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


def _register(kind, name, *, defaults=None, output=None, include=None):
    selection = _selection(include)
    if kind != "cli" and (not isinstance(name, str) or not name.startswith("/")):
        raise ValueError("A route path must start with '/'.")
    if output not in (None, "json"):
        raise ValueError("Use output='json' or omit output.")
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
        for previous in entries:
            if previous.name != label:
                continue
            for method in _METHODS[kind]:
                if method in _METHODS[previous.kind]:
                    raise ValueError(
                        f"Duplicate {method} {label} at lines {previous.line} and {line}. "
                        "Give each registration a distinct name or path."
                    )
        entries.append(
            Registration(kind, label, function, selection, overrides, output, line)
        )
        return function

    return attach


def cli(
    name: str | None = None,
    defaults: _Defaults | None = None,
    output: str | None = None,
) -> Callable[[_F], _F]:
    """Register a command. By default its name is the Python function name."""
    return _register("cli", name, defaults=defaults, output=output)


def get(path: str, include: _Include | None = None) -> Callable[[_F], _F]:
    """Register a GET path, optionally narrowing the public result fields."""
    return _register("get", path, include=include)


def post(path: str, include: _Include | None = None) -> Callable[[_F], _F]:
    """Register a POST path, optionally narrowing the public result fields."""
    return _register("post", path, include=include)


def ui(path: str) -> Callable[[_F], _F]:
    """Register a form and its submission handler at the same path."""
    return _register("ui", path)


def page(path: str) -> Callable[[_F], _F]:
    """Bind a read-only page factory and its component actions."""
    return _register("page", path)
