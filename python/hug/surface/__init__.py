"""Explicit, public client data. Reading a document never imports its author."""

import json
import re
from pathlib import Path

from .._components import _Layout, _Text

VERSION = "hug.surface/1"


def component(function):
    """Mark an ordinary factory. Slots are ordinary function arguments."""
    function.__hug_component__ = True
    return function


def node(kind, *children, **props):
    return {"kind": kind, **props, "children": [_describe(c) for c in children]}


def _describe(value):
    if isinstance(value, _Layout):
        return node(value.kind, *value.children, key=value.key)
    if isinstance(value, _Text):
        return node(value.kind, value=value.value, level=value.level)
    return value


def document(name, title, root, *, tokens=None, description=""):
    return validate(
        {
            "version": VERSION,
            "name": name,
            "title": title,
            "description": description,
            "tokens": tokens or {},
            "root": _describe(root),
        }
    )


def validate(model):
    if not isinstance(model, dict) or model.get("version") != VERSION:
        raise ValueError(f"Expected {VERSION}")
    if not re.fullmatch("[a-z][a-z0-9-]{0,62}", model.get("name", "")):
        raise ValueError("Use a lowercase application name")
    keys = set()

    def visit(item):
        if not isinstance(item, dict) or item.get("kind") not in (
            "column",
            "row",
            "heading",
            "text",
            "board",
            "notebook",
        ):
            raise ValueError("Unknown surface component")
        key = item.get("key")
        if key or item["kind"] in ("board", "notebook"):
            if not isinstance(key, str) or not key or key in keys:
                raise ValueError("Give each stateful component a unique key")
            keys.add(key)
        for child in item["children"]:
            visit(child)

    visit(model["root"])
    json.dumps(model, allow_nan=False)
    return model


def load(path):
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def save(model, path):
    Path(path).write_text(
        json.dumps(validate(model), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
