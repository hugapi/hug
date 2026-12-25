"""Hug 3 • native interfaces for ordinary Python functions."""

from ._registry import cli, get, post, ui

__all__ = ["cli", "get", "post", "ui"]


def __getattr__(name: str):
    if name == "docs":
        from importlib import import_module

        return import_module(".docs", __name__)
    raise AttributeError(name)
