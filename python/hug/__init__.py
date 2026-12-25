"""Hug 3 • native interfaces for ordinary Python functions."""

from ._components import (
    Email,
    File,
    NonEmpty,
    Page,
    TextArea,
    column,
    form,
    heading,
    row,
    table,
    text,
)
from ._errors import InputError
from ._lifespan import lifespan
from ._pages import HTML as html
from ._registry import assets, cli, get, page, post, site, stream, ui

__all__ = [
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
    "lifespan",
    "page",
    "post",
    "row",
    "site",
    "stream",
    "table",
    "text",
    "ui",
]


def __getattr__(name: str):
    if name == "docs":
        from importlib import import_module

        return import_module(".docs", __name__)
    raise AttributeError(name)
