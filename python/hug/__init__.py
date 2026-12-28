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
from ._registry import assets, cli, get, page, post, pwa, site, stream, ui
from ._table_proof import preview_table
from ._unique import Unique

__all__ = [
    "Busy",
    "Duration",
    "Email",
    "File",
    "InputError",
    "Length",
    "NonEmpty",
    "Page",
    "Range",
    "Reference",
    "TextArea",
    "Unique",
    "assets",
    "cli",
    "column",
    "ensure",
    "example",
    "form",
    "get",
    "heading",
    "html",
    "image",
    "lifespan",
    "link",
    "not_before",
    "page",
    "post",
    "preview_image",
    "preview_table",
    "pwa",
    "refresh",
    "require",
    "required_if",
    "requires_positive",
    "row",
    "site",
    "stream",
    "table",
    "text",
    "ui",
]

if TYPE_CHECKING:
    from . import docs as docs
    from . import library as library
    from . import schedule as schedule
    from . import store as store
else:

    def __getattr__(name: str):
        if name in ("docs", "library", "schedule", "store"):
            from importlib import import_module

            return import_module("." + name, __name__)
        raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | {"docs", "library", "schedule", "store"})
