"""Small public projections. Only a live session holds the event bindings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from hug._meaning import _Content

try:
    import hug._registry as _registry  # noqa: PLR0402 - the name of a missing one
except ModuleNotFoundError as error:
    if error.name != "hug._registry":
        raise
    from . import _ui_alone as _registry

if TYPE_CHECKING:
    from ._components import Form, _Success
    from ._ui_extension import Extension


@dataclass(frozen=True)
class Style:
    background: str | None = None
    color: str | None = None
    pressed: str | None = None
    focus: str | None = None
    disabled: str | None = None
    size: float | None = None
    bold: bool = False
    radius: float = 0
    padding: float = 0
    gap: float = 0
    width: float | None = None
    height: float | None = None
    flex: int = 1
    align: Literal["start", "center", "end"] = "center"

    def __post_init__(self):
        import math
        import re

        for name, value in vars(self).items():
            if name in ("background", "color", "pressed", "focus", "disabled"):
                if value is not None and (
                    type(value) is not str or not re.fullmatch("#[0-9a-fA-F]{6}", value)
                ):
                    raise ValueError("Use #RRGGBB colors")
            elif name == "align":
                if value not in ("start", "center", "end"):
                    raise ValueError("Unknown alignment")
            elif name == "bold":
                if type(value) is not bool:
                    raise ValueError("Use a boolean weight")
            elif value is None and name in ("size", "width", "height"):
                continue
            elif (
                type(value) not in (int, float)
                or not 0 <= value <= 10000
                or not math.isfinite(value)
            ):
                raise ValueError(f"Invalid {name}")
        if type(self.flex) is not int or self.flex < 1:
            raise ValueError("Use positive integer flex")


DEFAULT = Style()


@dataclass(frozen=True)
class Node(_Content):
    kind: str
    children: tuple[Node | Form, ...] = ()
    style: Style = DEFAULT
    key: str | None = None
    label: str = ""
    props: dict = field(default_factory=dict)
    shortcuts: tuple[str, ...] = ()
    callback: Callable | None = None
    args: tuple = ()
    event: dict[str, str] = field(default_factory=dict)

    refresh_on: tuple[str | _Success, ...] = ()
    read: Callable[[str], str | None] | None = None

    def __str__(self):
        if self.kind == "display" and type(self.label) is str:
            return self.label
        if self.kind in ("row", "column", "grid"):
            return "\n".join(
                str(child) if type(child) is Node else "[interactive]"
                for child in self.children
            )
        return "[interactive]"


def _check(schema, values):
    import math

    if type(values) is not dict or schema.keys() != values.keys():
        raise ValueError("Expected exactly the declared fields")
    values = values.copy()
    for name, kind in schema.items():
        value = values[name]
        if kind == "float" and type(value) is int and abs(value) < 2**53:
            values[name] = value = float(value)
        if (
            type(name) is not str
            or not name.isidentifier()
            or name.startswith("_")
            or type(value) not in (int, float, str, bool)
            or type(value).__name__ != kind
            or type(value) is float
            and not math.isfinite(value)
            or type(value) is int
            and abs(value) > 2**53 - 1
        ):
            raise ValueError(
                "Expected public, finite scalar fields of the declared types"
            )
    return values


class UI:
    __call__ = staticmethod(_registry.ui)
    Style = Style
    Node = Node

    @staticmethod
    def page(
        path: str,
        *,
        state: Callable,
        fallback: str = "Open with hug ui or hug web for interactive controls.",
    ):
        if (
            not callable(state)
            or type(fallback) is not str
            or not fallback.strip()
            or "{" in path
        ):
            raise ValueError("Use a fixed route, state factory and public fallback")
        return _registry._register("page", path, component=(state, fallback))

    @staticmethod
    def row(
        *children: Node | Form, style: Style = DEFAULT, key: str | None = None
    ) -> Node:
        return Node("row", children, style, key)

    @staticmethod
    def column(
        *children: Node | Form, style: Style = DEFAULT, key: str | None = None
    ) -> Node:
        return Node("column", children, style, key)

    @staticmethod
    def grid(
        *children: Node | Form,
        columns: int,
        style: Style = DEFAULT,
        key: str | None = None,
    ) -> Node:
        if type(columns) is not int or not 1 <= columns <= 64:
            raise ValueError("Choose 1–64 columns")
        return Node("grid", children, style, key, props={"columns": columns})

    @staticmethod
    def display(
        value: str,
        *,
        style: Style = DEFAULT,
        key: str | None = None,
        refresh_on: str | _Success | tuple[str | _Success, ...] | None = None,
        read: Callable[[str], str | None] | None = None,
    ) -> Node:
        """After a linked success, read public text using only the source key.

        Return None to show the ordinary value. Omit both options to disconnect.
        """
        sources = (
            ()
            if refresh_on is None
            else (refresh_on if isinstance(refresh_on, tuple) else (refresh_on,))
        )
        if (refresh_on is not None or read is not None) and (
            not sources or not key or not callable(read)
        ):
            raise ValueError("Give a linked display a key, refresh_on and read")
        return Node(
            "display", style=style, key=key, label=value, refresh_on=sources, read=read
        )

    @staticmethod
    def clock(
        *, style: Style = DEFAULT, key: str | None = None, elapsed: int | None = None
    ) -> Node:
        if elapsed is not None and (type(elapsed) is not int or elapsed < 0):
            raise ValueError("Use whole seconds")
        return Node(
            "clock",
            style=style,
            key=key,
            props={} if elapsed is None else {"elapsed": elapsed},
        )

    @staticmethod
    def button(
        label: str,
        action: Callable,
        /,
        *args,
        key: str,
        shortcuts: tuple[str, ...] = (),
        style: Style = DEFAULT,
        disabled: bool = False,
    ) -> Node:
        if not callable(action) or type(disabled) is not bool:
            raise ValueError("Bind a callable and boolean disabled state")
        return Node(
            "button",
            (),
            style,
            key,
            label,
            {},
            shortcuts,
            None if disabled else action,
            args,
        )

    @staticmethod
    def buttons(
        labels,
        action: Callable,
        /,
        *,
        shortcuts=None,
        style: Style | Callable[[str], Style] = DEFAULT,
    ) -> tuple[Node, ...]:
        """Bind each public label as its key and argument. Shortcuts are opt-in."""
        return tuple(
            UI.button(
                label,
                action,
                label,
                key=label,
                shortcuts=() if shortcuts is None else shortcuts.get(label, ()),
                style=style(label) if callable(style) else style,
            )
            for label in labels
        )

    @staticmethod
    def checkbox(
        label: str,
        checked: bool,
        action: Callable,
        /,
        *args,
        key: str,
        style: Style = DEFAULT,
        disabled: bool = False,
    ) -> Node:
        """Send the requested checked state by keyword after the bound arguments."""
        if (
            type(checked) is not bool
            or type(disabled) is not bool
            or not callable(action)
        ):
            raise ValueError("Bind a boolean state and callable to a checkbox")
        return Node(
            "checkbox",
            style=style,
            key=key,
            label=label,
            props={"checked": checked},
            callback=None if disabled else action,
            args=args,
            event={"checked": "bool"},
        )

    @staticmethod
    def custom(
        extension: Extension,
        props: dict,
        *children: Node | Form,
        key: str,
        on_change: Callable | None = None,
        style: Style = DEFAULT,
    ) -> Node:
        if extension.change is not None and any(
            type(name) is not str or not name.isidentifier() or name.startswith("_")
            for name in extension.change
        ):
            raise ValueError("Declare public event fields")
        props = _check(extension.schema, props)
        if on_change is not None and (
            extension.change is None or not callable(on_change)
        ):
            raise ValueError("Declare a change payload before binding an action")
        return Node(
            "custom",
            children,
            style,
            key,
            extension.fallback,
            {
                "name": extension.name,
                "targets": list(extension.targets),
                "values": dict(props),
            },
            callback=on_change,
            event=dict(extension.change or {}),
        )

    @staticmethod
    def windows(view: Callable, *, state: Callable | None = None):
        from ._ui_session import Windows

        return Windows(view, state=state)

    @staticmethod
    def session(view: Callable, *, state: Callable | None = None):
        from ._ui_session import Session

        return Session(view, state=state)


ui = UI()


def fallback_page(view, state, fallback):
    from ._meaning import text

    def page():
        return text(fallback)

    page.__name__ = view.__name__
    page.__module__ = view.__module__
    # A headless caller can omit the factory only when it is unambiguous.
    if getattr(view, "__hug_state__", state) is state:
        view.__hug_state__ = state
    else:
        view.__hug_state__ = None
    page.__hug_state__ = state
    page.__hug_view__ = view
    return page
