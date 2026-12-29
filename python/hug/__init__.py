"""Hug 3 • native interfaces for ordinary Python functions.

Try help(hug.form) for actions, help(hug.table) for paged views and
help(hug.store) for local dataclass collections. Use hug docs --manual
at the terminal for the offline guide.
"""

from typing import TYPE_CHECKING

from ._components import (
    Email,
    File,
    NonEmpty,
    Page,
    TextArea,
    column,
    form,
    heading,
    image,
    link,
    refresh,
    row,
    table,
    text,
)
from ._errors import Busy, InputError
from ._examples import example
from ._image_proof import preview_image
from ._invariants import (
    Duration,
    Length,
    Range,
    not_before,
    require,
    required_if,
    requires_positive,
)
from ._lifespan import lifespan
from ._pages import HTML as html
from ._postconditions import ensure
from ._references import Reference
from ._registry import (
    UNSET,
    Group,
    assets,
    cli,
    delete,
    get,
    head,
    mcp,
    mount,
    options,
    page,
    patch,
    post,
    put,
    pwa,
    route,
    site,
    stream,
    ui,
    web,
)
from ._response import FileResponse, Response, redirect
from ._table_proof import preview_table
from ._unique import Unique

__all__ = [
    "UNSET",
    "Argument",
    "Busy",
    "CliRunner",
    "Duration",
    "Email",
    "File",
    "FileResponse",
    "Group",
    "InputError",
    "Length",
    "NonEmpty",
    "Option",
    "Page",
    "Range",
    "Reference",
    "Response",
    "TestClient",
    "TextArea",
    "Unique",
    "assets",
    "cli",
    "column",
    "delete",
    "ensure",
    "example",
    "form",
    "get",
    "head",
    "heading",
    "html",
    "image",
    "lifespan",
    "link",
    "mcp",
    "mount",
    "not_before",
    "openapi",
    "options",
    "page",
    "patch",
    "post",
    "preview_image",
    "preview_table",
    "provider",
    "put",
    "pwa",
    "redirect",
    "refresh",
    "require",
    "required_if",
    "requires_positive",
    "route",
    "row",
    "site",
    "stream",
    "table",
    "text",
    "tui",
    "ui",
    "web",
]

if TYPE_CHECKING:
    from . import docs as docs
    from . import library as library
    from . import schedule as schedule
    from . import store as store
    from ._client import TestClient as TestClient
    from ._commands import Argument as Argument
    from ._commands import CliRunner as CliRunner
    from ._commands import Option as Option
    from ._openapi import openapi as openapi
    from ._providers import provider as provider
    from ._registry import tui as tui
else:

    def __getattr__(name: str):
        if name == "provider":
            from ._providers import provider

            return provider
        if name in ("Argument", "CliRunner", "Option"):
            from . import _commands

            return getattr(_commands, name)
        if name == "TestClient":
            from ._client import TestClient

            return TestClient
        if name == "openapi":
            from ._openapi import openapi

            return openapi
        if name in ("docs", "library", "schedule", "store", "tui"):
            from importlib import import_module

            return import_module("." + name, __name__)
        raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | {"docs", "library", "schedule", "store", "tui"})
