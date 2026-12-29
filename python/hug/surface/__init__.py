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


def document(name, title, root, *, tokens=None, description="", app_id=None):
    return validate(
        {
            **({"appId": app_id} if app_id is not None else {}),
            "version": VERSION,
            "name": name,
            "title": title,
            "description": description,
            "tokens": tokens or {},
            "root": _describe(root),
        }
    )


# Each level is public. Reject unknown fields before writing any output.
_PROPS = {
    "column": set(),
    "row": set(),
    "heading": {"value", "level"},
    "text": {"value", "level"},
    "board": {"items"},
    "notebook": {"items"},
    "album": {"items"},
    "story": {"items"},
    "feed": {"action", "unit"},
    "form": {"fields", "button", "action"},
    "register": {"fields", "button", "action", "items", "persist", "currency"},
    "extension": {"tag", "props", "schema", "fallback", "trust", "targets"},
}
_ROW_FIELDS = {
    "board": {"title", "detail", "x", "y"},
    "notebook": {"title", "body"},
    "register": {"label", "cents"},
    "album": {"photo", "title", "date"},
    "story": {"title", "paragraphs", "alt"},
}


def _public(obj, required, optional=()):
    if (
        not isinstance(obj, dict)
        or set(obj) - set(required) - set(optional)
        or set(required) - set(obj)
    ):
        raise ValueError(
            "Missing or undeclared public fields. Check the surface schema."
        )


def _check_node(item):
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("kind"), str)
        or item["kind"] not in _PROPS
    ):
        raise ValueError("Unknown surface component")
    kind = item["kind"]
    props = _PROPS[kind]
    optional = {"key"}
    if kind == "register":
        optional.update(("currency", "persist"))
    if kind == "text":
        optional.add("level")
    _public(item, {"kind", "children"} | (props - optional), optional)
    if not isinstance(item["children"], list) or (
        item["children"] and kind not in ("column", "row")
    ):
        raise ValueError("Only layouts take children")
    if kind == "heading" and (
        type(item["level"]) is not int or not 1 <= item["level"] <= 6
    ):
        raise ValueError("Choose heading levels one through six")
    if kind == "text" and item.get("level") is not None:
        raise ValueError("Only headings have levels")
    for prop in ("value", "unit", "button", "fallback"):
        if prop in item and not isinstance(item[prop], str):
            raise TypeError("Expected public text")
    if kind in _ROW_FIELDS:
        rows = item["items"]
        if not isinstance(rows, list) or (
            kind in ("notebook", "album", "story") and not rows
        ):
            raise ValueError("Supply collection items")
        for row in rows:
            _public(row, _ROW_FIELDS[kind])
            for field, value in row.items():
                if field in {"x", "y"}:
                    if type(value) not in (int, float) or not 0 <= value <= 100:
                        raise ValueError("Use board percentages from 0 to 100")
                elif field == "cents":
                    if type(value) is not int or abs(value) > 2**53 - 1:
                        raise ValueError("Use integer cents")
                elif field == "paragraphs":
                    if not isinstance(value, list) or not all(
                        isinstance(p, str) for p in value
                    ):
                        raise ValueError("Supply text paragraphs")
                elif not isinstance(value, str):
                    raise TypeError("Expected public text")
            if kind == "album":
                from datetime import date

                due = date.fromisoformat(row["date"])
                if (
                    not date(1900, 1, 1) <= due <= date(2200, 1, 1)
                    or due.isoformat() != row["date"]
                ):
                    raise ValueError("Use an ISO care date between 1900 and 2200")
            if kind == "album" and not re.fullmatch(
                r"[a-zA-Z0-9_-]+\.jpg", row["photo"]
            ):
                raise ValueError("Select an adjacent JPEG")
    if kind in ("form", "register"):
        if not isinstance(item["fields"], list) or not item["fields"]:
            raise ValueError("Supply public fields")
        seen = {}
        for field in item["fields"]:
            _public(
                field, {"name", "type", "required", "label", "control"}, {"numericHint"}
            )
            name = field["name"]
            if (
                not isinstance(name, str)
                or not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*", name)
                or name in seen
                or not isinstance(field["label"], str)
                or type(field["required"]) is not bool
            ):
                raise ValueError("Choose distinct public field names and labels")
            if (field["type"], field["control"]) not in (
                ("str", "text"),
                ("str", "textarea"),
                ("int", "number"),
                ("int", "currency"),
            ):
                raise ValueError("Unsupported input control")
            if "numericHint" in field and (
                field["type"] != "int" or type(field["numericHint"]) is not int
            ):
                raise ValueError("Expected a numeric hint")
            seen[name] = field["type"]
        if kind == "register" and (
            seen != {"label": "str", "cents": "int"}
            or type(item.get("persist", False)) is not bool
            or not re.fullmatch("[A-Z]{3}", item.get("currency", "USD"))
        ):
            raise ValueError("Use a label and integer cents in a register")
    if kind in ("feed", "register") and not item["action"]:
        raise ValueError("Declare the API route")


def validate(model):
    if not isinstance(model, dict) or model.get("version") != VERSION:
        raise ValueError(f"Expected {VERSION}")
    _public(
        model, {"name", "title", "root", "tokens", "description", "version"}, {"appId"}
    )
    if not all(isinstance(model[k], str) for k in ("title", "description", "name")):
        raise TypeError("Choose a public name, title and description")
    if "appId" in model and not re.fullmatch(
        r"[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*){2,}", model["appId"]
    ):
        raise ValueError("Use a reverse-domain application identifier")
    if not re.fullmatch("[a-z][a-z0-9-]{0,62}", model.get("name", "")):
        raise ValueError("Use a lowercase application name")
    if not isinstance(model.get("tokens"), dict):
        raise TypeError("Expected design tokens")
    for name, value in model["tokens"].items():
        if (
            not isinstance(value, str)
            or len(value) > 160
            or not re.fullmatch(r"[A-Za-z0-9#.,% ()_-]+", value)
            or re.search(r"url\s*\(", value, re.IGNORECASE)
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
        elif name in ("fontFile", "backgroundImage"):
            ext = "ttf" if name == "fontFile" else "(?:png|jpg)"
            if not re.fullmatch(r"[A-Za-z0-9_-]+\." + ext, value):
                raise ValueError("Select an adjacent TTF, PNG or JPEG file")
        elif name not in ("font", "shadow", "gradient", "duration"):
            raise ValueError(f"Unknown token {name}")
    keys = set()

    def visit(item):
        _check_node(item)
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
        if key is not None or kind in ("board", "notebook", "register", "album"):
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
    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose a regular document")
    model = validate(json.loads(path.read_text(encoding="utf-8")))
    style = path.with_suffix(".style.json")
    if style.is_symlink():
        raise ValueError("Choose a regular style file")
    if style.exists():
        apply_style(model, json.loads(style.read_text(encoding="utf-8")))
    return model


def named_layouts(model):
    """Collect stable nested layout keys, independent of sibling order."""
    layouts = {}

    def visit(item):
        for child in item["children"]:
            if child["kind"] in ("row", "column") and child.get("key"):
                layouts[child["key"]] = child
            visit(child)

    visit(model["root"])
    return layouts


def apply_style(model, style):
    if (
        not isinstance(style, dict)
        or not {"tokens", "version"}
        <= set(style)
        <= {"tokens", "layout", "version", "base", "layouts"}
        or style["version"] != VERSION
    ):
        raise ValueError("Expected versioned layout and tokens")
    layout = style.get("layout", model["root"]["kind"])
    if layout not in ("column", "row") or model["root"]["kind"] not in (
        "column",
        "row",
    ):
        raise ValueError("Choose a row or column root")
    overrides = style.get("layouts", {})
    if not isinstance(overrides, dict) or any(
        not isinstance(key, str)
        or not re.fullmatch("[a-zA-Z0-9_-]+", key)
        or kind not in ("row", "column")
        for key, kind in overrides.items()
    ):
        raise ValueError("Choose row or column for each named layout")
    for key, item in named_layouts(model).items():
        if key in overrides:
            item["kind"] = overrides[key]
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
        if (
            entry["type"] == "int"
            and not entry["required"]
            and re.fullmatch(r"-?[0-9]+", str(entry.get("default")))
        ):
            controls[-1]["numericHint"] = int(entry["default"])
    return node(
        "form",
        key=facts["name"],
        fields=controls,
        button=presentation["button"]["value"],
        action=action,
    )
