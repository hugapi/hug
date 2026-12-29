"""Explicit, public client data. Reading a document never imports its author."""

import hashlib
import json
import re
import stat
import unicodedata
import warnings
from copy import deepcopy
from pathlib import Path

from .._components import _Layout, _Text
from .composition import _apply_placements
from .composition import place as place
from .composition import placement_choices as placement_choices

VERSION = "hug.surface/1"


def bounds(scalar, **limits):
    """Compile the same public int/float range or str length used by Hug."""
    from .. import _native

    if scalar not in ("int", "float", "str") or any(
        type(value) not in (int, float) or (type(value) is int and abs(value) >= 2**53)
        for value in limits.values()
    ):
        raise ValueError("Choose portable public scalar bounds for this field.")
    rule = _native.ScalarRule(scalar, json.dumps(limits, allow_nan=False))
    return {"scalar": scalar, "limits": limits, "requirement": rule.requirement()}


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
    "calculation": {"title", "inputs", "outputs"},
    "board": {"items"},
    "notebook": {"items"},
    "album": {"items"},
    "story": {"items"},
    "feed": {"action", "unit", "scale"},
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


def calculation(title, *, inputs, outputs, key=None):
    """Declare local integer sliders and derived labels without a handler."""
    item = node("calculation", title=title, inputs=inputs, outputs=outputs)
    if key is not None:
        item["key"] = key
    _check_node(item)
    return item


def _check_calculation(item):
    inputs, outputs = item["inputs"], item["outputs"]
    if not all(
        isinstance(group, dict) and 1 <= len(group) <= 24 for group in (inputs, outputs)
    ):
        raise ValueError("Choose one to 24 inputs and outputs")
    if not isinstance(item["title"], str) or not item["title"].strip():
        raise ValueError("Name the calculation")
    limits = {}
    for name, slider in inputs.items():
        _public(slider, {"label", "min", "max", "initial"})
        if (
            not isinstance(name, str)
            or not re.fullmatch("[a-z][a-z0-9_]*", name)
            or not isinstance(slider["label"], str)
            or not slider["label"].strip()
            or any(type(slider[k]) is not int for k in ("min", "max", "initial"))
            or not -1000000
            <= slider["min"]
            <= slider["initial"]
            <= slider["max"]
            <= 1000000
            or not 1 <= slider["max"] - slider["min"] <= 10000
        ):
            raise ValueError("Choose a labelled integer range with up to 10000 steps")
        limits[name] = max(abs(slider["min"]), abs(slider["max"]))

    def bound(expr, depth=0):
        if isinstance(expr, str) and expr in limits:
            return limits[expr]
        if type(expr) is int and abs(expr) <= 1000000:
            return abs(expr)
        if (
            depth >= 8
            or not isinstance(expr, list)
            or len(expr) != 3
            or expr[0] not in ("+", "-", "*")
        ):
            raise ValueError("Use named inputs, bounded integers and +, - or *")
        a, b = bound(expr[1], depth + 1), bound(expr[2], depth + 1)
        limit = a * b if expr[0] == "*" else a + b
        if limit > 2**53 - 1:
            raise ValueError("Calculation exceeds the safe integer range")
        return limit

    for label, expr in outputs.items():
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Label each derived value")
        # JavaScript enumerates array-index properties first, unlike Python and Dart.
        if re.fullmatch(r"0|[1-9][0-9]{0,9}", label) and int(label) < 2**32 - 1:
            raise ValueError("Use descriptive output labels such as Year 2027")
        bound(expr)


def _visible_choice(text):
    # Match the Rust projection. Combining marks need a visible base.
    return (
        isinstance(text, str)
        and text.isprintable()
        and "\ufffd" not in text
        and any(
            c not in " \u115f\u1160\u2800\u3164\uffa0"
            and not unicodedata.category(c).startswith("M")
            for c in text
        )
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
    if kind == "feed":
        optional.add("scale")
        if item.get("scale", "percent") not in ("adaptive", "percent"):
            raise ValueError("Choose adaptive or percent scale for a feed")
    _public(item, {"kind", "children"} | (props - optional), optional)
    if not isinstance(item["children"], list) or (
        item["children"] and kind not in ("column", "row")
    ):
        raise ValueError("Only layouts take children")
    if kind == "calculation":
        _check_calculation(item)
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
                field,
                {"name", "type", "required", "label", "control"},
                {"numericHint", "hint", "rows", "choices", "bounds", "nullable"},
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
                ("float", "number"),
                ("bool", "select"),
                ("date", "date"),
                ("time", "time"),
                ("datetime", "datetime-local"),
                ("choice", "select"),
            ):
                raise ValueError("Unsupported input control")
            if type(field.get("nullable", False)) is not bool:
                raise ValueError("Use a boolean for nullable")
            if kind == "register" and field.get("nullable"):
                raise ValueError("Register entries require a label and integer amount")
            if "bounds" in field:
                rule = field["bounds"]
                _public(rule, {"scalar", "limits", "requirement"})
                if not isinstance(rule["limits"], dict) or rule != bounds(
                    field["type"], **rule["limits"]
                ):
                    raise ValueError("Use matching scalar bounds and requirement text")
            if field["type"] == "choice":
                options = field.get("choices")
                if (
                    not isinstance(options, list)
                    or not options
                    or not all(map(_visible_choice, options))
                    or len(set(options)) != len(options)
                ):
                    raise ValueError("Choose distinct nonblank public text options")
            elif "choices" in field:
                raise ValueError("Only choice fields take options")
            if "rows" in field and (
                field["control"] != "textarea"
                or type(field["rows"]) is not int
                or not 2 <= field["rows"] <= 40
            ):
                raise ValueError("Use two to forty rows on a text area")
            if "hint" in field and not isinstance(field["hint"], str):
                raise TypeError("Expected a public field hint")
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
        elif name == "icon":
            if value not in (
                "panels",
                "note",
                "leaf",
                "angle",
                "tide",
                "wave",
            ) and not (re.fullmatch(r"[.#]{8}( [.#]{8}){7}", value) and "#" in value):
                raise ValueError(
                    "Choose a launcher symbol or eight rows of eight dots and hashes"
                )
        elif name in ("fontFile", "backgroundImage"):
            ext = "ttf" if name == "fontFile" else "(?:png|jpg)"
            if not re.fullmatch(r"[A-Za-z0-9_-]+\." + ext, value):
                raise ValueError("Select an adjacent TTF, PNG or JPEG file")
        elif name not in ("font", "shadow", "gradient", "duration"):
            raise ValueError(f"Unknown token {name}")
    keys = set()
    extensions = {}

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
            # A renderer binds once per tag. A second instance cannot change its grants.
            contract = (frozenset(ext.targets), ext.schema, ext.trust)
            if extensions.setdefault(ext.name, contract) != contract:
                raise ValueError(
                    "Use consistent targets, trust and schema for each widget tag"
                )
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


def style_digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def style_layers(path):
    """Read each complete style with its exact predecessor as fallback."""
    source = Path(path)
    layers = []
    previous = None
    for index, suffix in enumerate((".style.json", ".style.2.json", ".style.3.json")):
        file = source.with_suffix(suffix)
        try:
            if not stat.S_ISREG(file.lstat().st_mode):
                raise ValueError("Choose a regular style file")
            raw = file.read_bytes()
        except FileNotFoundError:
            layers.append(None)
            continue
        settings = json.loads(raw)
        if not isinstance(settings, dict):
            raise TypeError("Choose a versioned style document")
        if index == 0 and ("previousStyle" in settings or "orders" in settings):
            raise ValueError("Store ordered layouts in the version 2 style file")
        if index < 2 and (
            "placements" in settings or "groups" in settings or "layer" in settings
        ):
            raise ValueError("Store group transfers in the version 3 style file")
        if index == 2 and settings.get("layer") != 3:
            raise ValueError("Expected style layer 3")
        if index and (
            "previousStyle" not in settings
            or settings["previousStyle"] != style_digest(previous)
        ):
            raise ValueError(
                f"Check {file.name}. Restore the original fallback or move the newer style aside before reopening."
            )
        layers.append(raw)
        previous = raw
    return tuple(layers)


def style_snapshot(path):
    """Read the two styles used by earlier ordering clients."""
    legacy, ordered, grouped = style_layers(path)
    if grouped is not None:
        raise ValueError(
            "Install a Studio version that supports group changes before editing this project"
        )
    return ordered or legacy, legacy


def load(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose a regular document")
    source = path.read_bytes()
    model = validate(json.loads(source))
    active = next(
        (raw for raw in reversed(style_layers(path)) if raw is not None), None
    )
    if active is not None:
        settings = json.loads(active)
        if isinstance(settings, dict):
            settings.pop("previousStyle", None)
            settings.pop("layer", None)
        changed = (
            isinstance(settings, dict)
            and "base" in settings
            and settings["base"] != hashlib.sha256(source).hexdigest()
        )
        ignored = []
        orders = []
        placements = []
        apply_style(
            model,
            settings,
            stale_controls=ignored if changed else None,
            stale_orders=orders if changed else None,
            stale_placements=placements if changed else None,
        )
        if placements:
            warnings.warn("Group changes ignored. " + placements[0], stacklevel=2)
        if orders:
            warnings.warn(
                "Changed child groups use source order. Reset order in Studio for "
                + ", ".join(orders),
                stacklevel=2,
            )
        if ignored:
            warnings.warn(
                "Incompatible controls ignored. Choose Inherit in Studio for "
                + ", ".join(ignored),
                stacklevel=2,
            )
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


def named_fields(model):
    """Index public controls by stable form key and parameter name."""
    fields = {}

    def visit(item):
        if item["kind"] in {"form", "register"} and item.get("key"):
            for field in item["fields"]:
                fields[f"{item['key']}.{field['name']}"] = field
        for child in item["children"]:
            visit(child)

    visit(model["root"])
    return fields


def _style_fields(model, changes, stale_controls):
    if not isinstance(changes, dict):
        raise TypeError("Use a mapping of named field settings")
    fields = named_fields(model)
    for key, options in changes.items():
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]+\.[a-zA-Z][a-zA-Z0-9_]*", key)
            or not isinstance(options, dict)
            or not set(options) <= {"label", "hint", "control"}
            or any(
                not isinstance(v, str)
                or not v.strip()
                or len(v) > 256
                or not v.isprintable()
                for v in options.values()
            )
        ):
            raise ValueError("Use a label, hint or text control for each named field")
        control = options.get("control")
        if control is not None and control not in ("text", "textarea"):
            raise ValueError("Only text and textarea are interchangeable")
        if key not in fields:
            continue
        field = fields[key]
        if control and field["type"] != "str":
            if stale_controls is None:
                raise ValueError("Only text fields may switch to a text area")
            stale_controls.append(key)
            options = {k: v for k, v in options.items() if k != "control"}
        if control == "text":
            field.pop("rows", None)
        field.update(options)


def child_orders(model, *, placements=None, groups=None):
    """Return movable sibling keys in source order. Unkeyed slots stay fixed."""
    if placements or groups:
        model = deepcopy(model)
        _apply_placements(model, placements or {}, additions=groups or {})
    groups = {}
    for parent, layout in {"@root": model["root"], **named_layouts(model)}.items():
        keys = [child["key"] for child in layout["children"] if child.get("key")]
        if len(keys) >= 2:
            groups[parent] = keys
    return groups


def _order_children(model, orders, stale):
    if not isinstance(orders, dict):
        raise TypeError("Expected an order per layout")
    layouts = {"@root": model["root"], **named_layouts(model)}
    for parent, keys in orders.items():
        if (
            not isinstance(parent, str)
            or not re.fullmatch(r"@root|[a-zA-Z0-9_-]+", parent)
            or not isinstance(keys, list)
            or len(keys) < 2
            or not all(
                isinstance(k, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", k) for k in keys
            )
            or len(set(keys)) != len(keys)
        ):
            raise ValueError("Expected an ordered list of unique child keys")
        children = layouts[parent]["children"] if parent in layouts else []
        movable = {child["key"]: child for child in children if child.get("key")}
        if movable.keys() != set(keys):
            if stale is None:
                raise ValueError(
                    f"Reset order for {parent}. Include every named child of this layout exactly once."
                )
            stale.append(parent)
            continue
        ordered = iter(keys)
        children[:] = [
            movable[next(ordered)] if child.get("key") else child for child in children
        ]


def apply_style(
    model, style, *, stale_controls=None, stale_orders=None, stale_placements=None
):
    """Check the whole proposal before editing any caller-owned node."""
    _apply_style(
        deepcopy(model),
        style,
        [] if stale_controls is not None else None,
        [] if stale_orders is not None else None,
        [] if stale_placements is not None else None,
    )
    return _apply_style(model, style, stale_controls, stale_orders, stale_placements)


def _apply_style(model, style, stale_controls, stale_orders, stale_placements):
    if (
        not isinstance(style, dict)
        or not {"tokens", "version"}
        <= set(style)
        <= {
            "tokens",
            "layout",
            "version",
            "base",
            "layouts",
            "fields",
            "orders",
            "placements",
            "groups",
        }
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
    rejected = [] if stale_placements is not None else None
    if "placements" in style or "groups" in style:
        validate(model)
        _apply_placements(
            model,
            style.get("placements", {}),
            rejected,
            additions=style.get("groups", {}),
        )
    if rejected:
        stale_placements.extend(rejected)
        # A regenerated source may have taken the same key as a Studio group.
        overrides = {
            k: v for k, v in overrides.items() if k not in style.get("groups", {})
        }
    for key, item in named_layouts(model).items():
        if key in overrides:
            item["kind"] = overrides[key]
    if "orders" in style:
        validate(model)
        orders = style["orders"]
        if rejected and isinstance(orders, dict):
            orders = {
                k: v for k, v in orders.items() if k not in style.get("groups", {})
            }
        _order_children(model, orders, stale_orders)
    _style_fields(model, style.get("fields", {}), stale_controls)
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


def from_inspection(facts):
    """Build the inert document printed by hug inspect FUNCTION --surface.

    Pass public source evidence from --json --presentation. No target import
    or handler call is necessary. This function never assigns an API route.
    """
    from .. import _native

    return validate(
        json.loads(_native.surface_document(json.dumps(facts, allow_nan=False)))
    )


def inferred(facts, *, action=None):
    """Compose the projected form with an explicitly chosen same-origin route."""
    model = from_inspection(facts)
    form = model["root"]["children"][1]
    form["action"] = action
    validate(model)
    return form
