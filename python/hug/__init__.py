"""Hug 3 • native interfaces for ordinary Python functions."""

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
    row,
    table,
    text,
)
from ._errors import Busy, InputError
from ._lifespan import lifespan
from ._pages import HTML as html
from ._registry import assets, cli, get, page, post, site, stream, ui

__all__ = [
    "Busy",
    "Email",
    "File",
    "InputError",
    "NonEmpty",
    "Page",
    "TextArea",
    "assets",
    "cli",
    "column",
    "form",
    "get",
    "heading",
    "html",
    "image",
    "lifespan",
    "link",
    "page",
    "post",
    "row",
    "site",
    "stream",
    "table",
    "text",
    "ui",
]

if TYPE_CHECKING:
    from . import docs as docs
else:

    def __getattr__(name: str):
        if name == "docs":
            from importlib import import_module

            return import_module(".docs", __name__)
        raise AttributeError(name)
