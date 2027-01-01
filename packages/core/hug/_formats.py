"""Scoped, typed transformations of public results. No encoders here."""

import inspect
import typing
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import is_dataclass
from decimal import Decimal
from types import SimpleNamespace

from ._meaning import Page, _Content, _Image
from ._public import (
    ConversionError,
    _any,
    _build,
    _wrong,
    dictionary_fields,
    fields,
    is_dictionary,
)

_F = typing.TypeVar("_F", bound=Callable[..., typing.Any])


def declare(group, kinds, to, interface, opaque=False):
    if type(opaque) is not bool:
        raise TypeError("Use opaque=True only for trusted foreign scalar adapters.")
    if not isinstance(to, str) or not to.isidentifier():
        raise ValueError("Name a representation, such as json, text or ui.")
    if interface not in ("", "cli", "http", "mcp", "tui", "desktop", "web"):
        raise ValueError("Unknown output interface.")

    def register(fn):
        params = list(inspect.signature(fn).parameters.values())
        if (
            len(params) != 1
            or params[0].kind
            not in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
            or inspect.iscoroutinefunction(fn)
        ):
            raise TypeError(
                "Use a synchronous converter with one positional parameter."
            )
        try:
            hints = typing.get_type_hints(fn, include_extras=True)
        except NameError:
            raise TypeError("Import the types in the converter annotations.") from None
        targets = kinds or (hints.get(params[0].name),)
        output = hints.get("return", typing.Any)
        if output is typing.Any:
            raise TypeError("Declare the converter's public return type.")
        keys = []
        for kind in targets:
            if not isinstance(kind, type) or kind in (typing.Any, object):
                raise TypeError("Specify a concrete type or annotate the parameter.")
            if opaque and (
                is_dataclass(kind)
                or is_dictionary(kind)
                or issubclass(kind, (_Content, dict, list, set, tuple))
            ):
                raise TypeError(
                    "Records, collections and semantic content require public projection."
                )
            keys.append((to, interface, kind))
        if group is not None:
            group._open()
            table = group._formats
        else:
            table = fn.__globals__.setdefault("__hug_formats__", {})
        if len(set(keys)) != len(keys) or table.keys() & set(keys):
            raise ValueError(
                f"Duplicate {to} converter for {', '.join(t.__name__ for t in targets)} in this scope."
            )
        table.update(dict.fromkeys(keys, (fn, output, opaque)))
        return fn

    return register


def formats(function, to, interface="", groups=()):
    """Resolve outer to inner, with handler-specific declarations last."""
    module = getattr(function, "__globals__", {}).get("__hug_formats__", {})
    result = {}
    tables = (
        module,
        *(g._formats for g in groups),
        getattr(function, "__hug_formats__", {}),
    )
    # Structured defaults never displace a declared human view.
    for target in dict.fromkeys(
        ("structured", "text", to) if to == "ui" else ("structured", to)
    ):
        for table in tables:
            for channel in dict.fromkeys(("", interface)):
                for (name, owner, kind), converter in table.items():
                    if (name, owner) == (target, channel):
                        result[kind] = converter
    return result


def override(
    function: Callable[..., typing.Any],
    *kinds: type,
    to: str,
    interface: str = "",
    opaque: bool = False,
) -> Callable[[_F], _F]:
    """Attach a presentation to this handler without wrapping it."""
    scope = SimpleNamespace(
        _formats=function.__dict__.setdefault("__hug_formats__", {}), _open=lambda: None
    )
    return declare(scope, kinds, to, interface, opaque)


_paired = ContextVar("paired_views", default=None)


@contextmanager
def paired_views():
    """Share converter results only while building two views of one result."""
    pair = SimpleNamespace(cache={})
    token = _paired.set(pair)
    try:
        yield
    finally:
        # A copied context can outlive this call. Release its references too.
        pair.cache = None
        _paired.reset(token)


class _HasLabel(Exception):
    """Stop the projection probe at the first applicable text converter."""


class Plan(dict):
    """Record recursion cache for one projection and its immutable choices."""

    def __init__(
        self, converters, semantic, source=False, active=(), *, probe=None, labels=()
    ):
        super().__init__()
        self.converters, self.semantic = converters, semantic
        self.source, self.active = source, active
        self.probe = probe
        self.labels = labels

    def select(self, hint, wire):
        if hint is typing.Any:
            return self.dynamic
        if not isinstance(hint, type):
            return None
        if issubclass(hint, _Image) or self.semantic and issubclass(hint, _Content):

            def content(value, where, depth, wire):
                if type(value) is not hint:
                    raise _wrong(where, "expected the declared content")
                return str(value)

            return content
        if self.source and hint is Decimal:

            def exact(value, where, depth, wire):
                if type(value) is not Decimal or not value.is_finite():
                    raise _wrong(where, "expected a finite decimal")
                return value

            return exact
        if hint not in self.converters:
            return None
        if hint in self.active:
            raise TypeError(f"Recursive output conversion for {hint.__name__}.")
        fn, output, opaque = self.converters[hint]
        if opaque:

            def source(value, where, depth, wire):
                if type(value) is not hint:
                    raise _wrong(where, "expected the exact registered opaque type")
                return value
        else:
            source = _build(hint, Plan({}, True, True), wire)
        if self.probe is not None:
            # Use the same declared fields, union branches and dynamic dispatch
            # as actual projection, without invoking any application converter.
            def check(value, where, depth, wire):
                source(value, where, depth, wire)
                if hint in self.probe:
                    raise _HasLabel

            return check

        target = _build(
            output,
            Plan(
                self.converters, True, active=(*self.active, hint), labels=self.labels
            ),
            wire,
        )

        def convert(value, where, depth, wire):
            public = source(value, where, depth, wire)
            try:
                pair = _paired.get()
                cache = pair.cache if pair else None
                if cache is None:
                    shown = fn(public)
                else:
                    # Hold the original so its identity cannot be recycled.
                    # Each view still checks and projects the converted result.
                    key = (where, id(value), hint, id(fn))
                    if key not in cache:
                        # Application callbacks may start independent projections.
                        token = _paired.set(None)
                        try:
                            cache[key] = (value, fn(public))
                        finally:
                            _paired.reset(token)
                    shown = cache[key][1]
                return target(shown, where, depth + 1, wire)
            except Exception:  # noqa: BLE001 - withhold application details
                raise ConversionError(
                    str(_wrong(where, f"{hint.__name__} conversion failed"))
                ) from None

        return convert

    def dynamic(self, value, where, depth, wire):
        if depth > 64:
            raise _wrong(where, "the result is nested too deeply")
        # Resolve human labels independently. A more specific JSON view
        # must not shadow an inherited label in the MCP text channel.
        for kind in type(value).__mro__ if self.labels else ():
            if kind in self.labels:
                return self.select(kind, wire)(value, where, depth, wire)
        for kind in type(value).__mro__:
            if kind in self.converters:
                return self.select(kind, wire)(value, where, depth, wire)
        if isinstance(value, _Image) or self.semantic and isinstance(value, _Content):
            return str(value)
        if (
            is_dataclass(type(value))
            and self.converters
            and not isinstance(value, _Content)
        ):
            try:
                show = _build(type(value), self, wire)
            except (NameError, TypeError):
                raise _wrong(where, "declare a supported public result type") from None
            return show(value, where, depth, wire)
        return _any(value, where, depth, wire, self.dynamic)


def _unwrapped(hint):
    """Look through transparent wrappers, but never through a collection."""
    seen = set()
    while id(hint) not in seen:
        seen.add(id(hint))
        if type(hint).__name__ == "TypeAliasType":
            hint = hint.__value__
        elif typing.get_origin(hint) is typing.Annotated:
            hint = typing.get_args(hint)[0]
        else:
            return type(None) if hint is None else hint
    return hint


def dynamic_result(hint):
    """A transparent alias or annotation does not fix the representation."""
    return _unwrapped(hint) in (typing.Any, inspect.Signature.empty)


def declared_converter(hint, choices):
    """Return the converter for the whole declaration, excluding nested items."""
    kind = _unwrapped(hint)
    return choices.get(kind) if isinstance(kind, type) else None


def declared_text(hint, human, structured):
    return declared_converter(hint, human) != declared_converter(hint, structured)


def runtime_text(value, human, structured):
    """Only a top-level, deliberate text converter offers another media type."""
    for kind in type(value).__mro__:
        if kind in human:
            return human[kind] != structured.get(kind)
    return False


def projection(hint, converters, *, semantic=True, wire=True, labels=()):
    if hint is inspect.Signature.empty:
        hint = typing.Any
    show = _build(hint, Plan(converters, semantic, labels=labels), wire)
    return lambda value: show(value, "result", 0, wire)


def present(
    function: Callable[..., typing.Any],
    value: object,
    *,
    to: str = "json",
    interface: str = "",
    group: typing.Any = None,
) -> typing.Any:
    """Project an existing result. Never invoke the handler."""
    hint = typing.get_type_hints(function, include_extras=True).get(
        "return", typing.Any
    )
    choices = formats(function, to, interface, (group,) if group else ())
    return projection(hint, choices)(value)


def text_overrides(function, groups=()):
    """The MCP labels that differ from neutral structured defaults."""
    base = formats(function, "structured", "mcp", groups)
    text = formats(function, "text", "mcp", groups)
    return {k: v for k, v in text.items() if base.get(k) != v}


def human_projection(function, hint, groups=()):
    """Use MCP's checked structured result unless a text view applies."""
    labels = text_overrides(function, groups)
    if not labels or not applies(hint, labels, False):
        return None
    structured = formats(function, "json", "mcp", groups)
    # Keep the structured projection for siblings without a human view.
    choices = structured | labels
    show = projection(hint, choices, labels=labels)
    if hint is inspect.Signature.empty:
        hint = typing.Any
    probe = _build(hint, Plan(choices, True, probe=labels, labels=labels), True)

    def human(value):
        try:
            probe(value, "result", 0, True)
        except _HasLabel:
            return show(value)
        return None

    return human


def applies(hint, choices, semantic, parents=()):
    if hint is None:
        hint = type(None)
    if (typing.get_origin(hint) or hint) is Sequence and not typing.get_args(hint):
        return bool(choices)
    if type(hint).__name__ == "TypeAliasType":
        if hint in parents:
            return False
        return applies(hint.__value__, choices, semantic, (*parents, hint))
    if hint in (typing.Any, inspect.Signature.empty, list, tuple, set, dict, Page):
        return bool(choices)
    if isinstance(hint, type):
        if (
            hint in choices
            or issubclass(hint, _Image)
            or semantic
            and issubclass(hint, _Content)
        ):
            return True
        if hint in parents:
            return False
        if is_dictionary(hint):
            children = dictionary_fields(hint)[0].values()
        elif is_dataclass(hint):
            children = fields(hint).values()
        else:
            return False
    else:
        children = typing.get_args(hint)
    return any(
        applies(child, choices, semantic, (*parents, hint)) for child in children
    )
