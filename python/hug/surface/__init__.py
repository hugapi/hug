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
    if not isinstance(model.get("tokens"), dict):
        raise TypeError("Expected design tokens")
    for name, value in model["tokens"].items():
        if (
            not isinstance(value, str)
            or len(value) > 160
            or not re.fullmatch(r"[A-Za-z0-9#.,% ()_-]+", value)
            or "url" in value.lower()
        ):
            raise ValueError(f"Invalid token {name}")
        if name in (
            "paper",
            "ink",
            "accent",
            "darkPaper",
            "darkInk",
            "darkAccent",
            "hover",
            "focus",
        ):
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError(f"Use a six-digit color for {name}")
        elif name in ("gap", "radius", "breakpoint", "border"):
            if not re.fullmatch(r"[0-9]{1,4}px", value):
                raise ValueError(f"Use whole pixels for {name}")
        elif name not in ("font", "shadow", "gradient", "duration"):
            raise ValueError(f"Unknown token {name}")
    keys = set()

    def visit(item):
        if not isinstance(item, dict) or item.get("kind") not in (
            "column",
            "row",
            "heading",
            "text",
            "board",
            "notebook",
            "form",
            "register",
            "album",
            "feed",
            "story",
            "extension",
        ):
            raise ValueError("Unknown surface component")
        key = item.get("key")
        kind = item["kind"]
        if kind == "extension":
            from .extensions import Extension

            if not re.fullmatch("[a-z][a-z0-9]*-[a-z0-9-]+", item["tag"]):
                raise ValueError("Choose a custom element name")
            ext = Extension(
                item["tag"],
                tuple(item["targets"]),
                item["schema"],
                item["fallback"],
                item["trust"],
            )
            ext.widget(**item["props"])
        if (
            kind in ("feed", "form", "register")
            and item.get("action") is not None
            and not re.fullmatch(r"/api/[a-z][a-z0-9_-]*", item["action"])
        ):
            raise ValueError("Use an explicit same-origin /api/ action")
        if kind in ("board", "notebook", "register", "album"):
            if not isinstance(item.get("items"), list) or (
                kind in ("notebook", "album") and not item["items"]
            ):
                raise ValueError("Supply collection items")
            for row in item["items"]:
                if not isinstance(row, dict):
                    raise TypeError("Use named fields")
                if kind == "board" and not all(
                    type(row.get(k)) in (int, float) and 0 <= row[k] <= 100
                    for k in ("x", "y")
                ):
                    raise ValueError("Use board percentages between 0 and 100")
                for field in {
                    "board": ["title", "detail"],
                    "notebook": ["title", "body"],
                    "register": ["label"],
                    "album": ["title", "date"],
                }[kind]:
                    if not isinstance(row.get(field), str):
                        raise TypeError(f"Missing {field}")
        if key or kind in ("board", "notebook", "register", "album"):
            if (
                not isinstance(key, str)
                or not re.fullmatch("[a-zA-Z0-9_-]+", key)
                or key in keys
            ):
                raise ValueError("Give each stateful component a unique key")
            keys.add(key)
        for child in item["children"]:
            visit(child)

    visit(model["root"])
    json.dumps(model, allow_nan=False)
    return model


def load(path):
    path = Path(path)
    model = validate(json.loads(path.read_text(encoding="utf-8")))
    style = path.with_suffix(".style.json")
    if style.is_symlink():
        raise ValueError("Choose a regular style file")
    if style.exists():
        apply_style(model, json.loads(style.read_text(encoding="utf-8")))
    return model


def apply_style(model, style):
    if (
        not isinstance(style, dict)
        or set(style) != {"tokens", "layout", "version"}
        or style["version"] != VERSION
    ):
        raise ValueError("Expected versioned layout and tokens")
    layout = style["layout"]
    if layout not in ("column", "row") or model["root"]["kind"] not in (
        "column",
        "row",
    ):
        raise ValueError("Choose a row or column root")
    model["root"]["kind"] = layout
    if not isinstance(style["tokens"], dict):
        raise TypeError("Expected design tokens")
    model["tokens"].update(style["tokens"])
    return validate(model)


def save(model, path):
    Path(path).write_text(
        json.dumps(validate(model), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def inferred(facts, *, action=None):
    """Project hug inspect TARGET --json --presentation without importing TARGET."""
    if (
        facts.get("version") != 1
        or facts.get("public") is not True
        or facts.get("evidence") != "source"
    ):
        raise ValueError("Select a public source function with presentation evidence")
    presentation = facts["presentation"]
    fields = {f["name"]: f for f in facts["fields"]}
    controls = []
    for name in presentation["order"]["value"]:
        entry = fields[name]
        if name.startswith("_") or entry["type"] not in ("int", "str"):
            raise ValueError("Choose public text or integer fields")
        style = presentation["fields"][name]
        controls.append(
            {
                "name": name,
                "label": style["label"]["value"],
                "control": entry["control"],
                "type": entry["type"],
                "required": entry["required"],
            }
        )
    return node(
        "form",
        key=facts["name"],
        fields=controls,
        button=presentation["button"]["value"],
        action=action,
    )
