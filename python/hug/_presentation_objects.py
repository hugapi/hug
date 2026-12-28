"""Bounded snapshots for a trusted local workspace only.

Never use this module for public responses. No generic repr, serialization,
attribute traversal or iterator consumption. Optional adapters use loaded types.
"""

import base64
import datetime as dt
import decimal
import io
import pathlib
import sys
import types
from collections import Counter
from itertools import islice

from ._explorer_call import _declared, _stored, _visible_field
from ._explorer_call import _hidden as _private


def type_name(value):
    name = type.__dict__["__name__"].__get__(type(value))
    return name[:100] if type(name) is str else "object"


def qualified_type(value):
    module = type.__dict__["__module__"].__get__(type(value))
    if type(module) is str and module != "builtins":
        return f"{module[:160]}.{type_name(value)}"
    return type_name(value)


def _loaded(module, name):
    obj = sys.modules.get(module)
    return vars(obj).get(name) if type(obj) is types.ModuleType else None


def _pint_type(cls, name):
    # A registry creates its own Quantity and Unit classes. Require the
    # registry's actual declaration, never an arbitrary user subclass.
    base = _loaded("pint.registry", name)
    if cls is base:
        return True
    if base is None or type(cls) is not type(base):
        return False
    namespace = type.__dict__["__dict__"].__get__(cls)
    registry = namespace.get("_REGISTRY")
    return (
        type(registry) is _loaded("pint.registry", "UnitRegistry")
        and vars(registry).get(name) is cls
        and any(c is base for c in type.__dict__["__mro__"].__get__(cls))
    )


def _clip(text, size=160):
    return text[:size] + ("…" if len(text) > size else "")


def _numpy_scalar(cls):
    # Only built-in scalar implementations. A subclass can override str/item.
    if "numpy" not in sys.modules:
        return False
    return any(
        cls is _loaded("numpy", name)
        for name in (
            "bool_",
            "int8",
            "int16",
            "int32",
            "int64",
            "longlong",
            "uint8",
            "uint16",
            "uint32",
            "uint64",
            "ulonglong",
            "float16",
            "float32",
            "float64",
            "longdouble",
            "complex64",
            "complex128",
            "clongdouble",
        )
    )


def _cell(value):
    cls = type(value)
    if cls is str:
        return _clip(value)
    if cls is decimal.Decimal:
        return _clip(str(value))
    if cls is int and value.bit_length() > 1024:
        return f"{value.bit_length()}-bit integer"
    if value is None or any(
        cls is t for t in (bool, int, float, complex, dt.timedelta)
    ):
        return str(value)
    if cls is dt.date or (
        (cls is dt.datetime or cls is dt.time)
        and (value.tzinfo is None or type(value.tzinfo) is dt.timezone)
    ):
        return value.isoformat()
    if cls is bytes:
        return value[:32].hex(" ") + (" …" if len(value) > 32 else "")
    if _numpy_scalar(cls):
        return str(value)
    return f"‹{type_name(value)}›"


def _hidden(key):
    return type(key) is str and (key.startswith("_") or len(key) > 256 or _private(key))


def _tree(value, depth, budget, *, start=0, limit=20):
    budget[0] -= 1
    cls = type(value)
    mapping = cls is dict or cls is Counter
    if not mapping and not any(cls is t for t in (list, tuple, set, frozenset)):
        return _cell(value)
    if depth == 0 or budget[0] <= 0:
        return f"‹{type_name(value)} · {len(value)}›"
    items = value.items() if mapping else enumerate(value)
    children = []
    page = [
        (key, item)
        for key, item in islice(items, start, start + limit)
        if not _hidden(key)
    ]
    for index, (key, child) in enumerate(page):
        # Reserve space for each sibling even when the first child is cyclic.
        if budget[0] <= 0:
            break
        allowance = max(1, budget[0] // (len(page) - index))
        remaining = [allowance]
        children.append([_cell(key), _tree(child, depth - 1, remaining)])
        budget[0] -= allowance - remaining[0]
    return {"type": type_name(value), "count": len(value), "items": children}


def _summary(node):
    if type(node) is str:
        return node
    body = ", ".join(f"{key}: {_summary(value)}" for key, value in node["items"])
    if len(node["items"]) < node["count"]:
        body += " …"
    return "{" + body + "}"


def _table(columns, rows, count, offset):
    return {
        "kind": "table",
        "text": f"{count} rows · {len(columns)} visible columns",
        "columns": columns,
        "rows": rows,
        "offset": offset,
        "count": count,
    }


def _image(value):
    width, height = value.size
    result = {"kind": "image", "text": f"{width} × {height} · {value.mode}"}
    if 0 < width * height <= 16_000_000:
        image = value.copy()
        image.thumbnail((384, 384))
        output = io.BytesIO()
        clean = image.convert("RGBA")
        clean.info.clear()
        clean.save(output, format="PNG")
        levels = " .:-=+*#%@"
        thumb = clean.convert("L")
        thumb.thumbnail((32, 12))
        result["ascii"] = [
            "".join(
                levels[thumb.getpixel((x, y)) * 9 // 255] for x in range(thumb.width)
            )
            for y in range(thumb.height)
        ]
        result["png"] = base64.b64encode(output.getvalue()).decode("ascii")
    return result


def _fields(value):
    cls = type(value)
    metadata = _declared(cls, "__dataclass_fields__")
    if metadata is None:
        metadata = _declared(cls, "__pydantic_fields__")
    if type(metadata) is not dict:
        return None
    fields = {}
    for key, field in islice(metadata.items(), 50):
        if type(key) is not str or _hidden(key) or not _visible_field(field):
            continue
        try:
            fields[key] = _stored(value, key)
        except (AttributeError, TypeError):
            continue
    return fields


def present(value, *, offset=0, limit=20):
    """Return an inert JSON view. A preview failure never retries a call."""
    try:
        return _preview(value, max(0, min(offset, 1_000_000)), max(1, min(50, limit)))
    except Exception:  # noqa: BLE001 - isolate optional adapter failures
        return {"kind": "opaque", "text": f"{type_name(value)} · Preview unavailable"}


def _preview(value, start, limit):
    cls = type(value)
    end = start + limit
    if cls is str:
        return {"kind": "text", "text": _clip(value, 8192)}
    if cls is bytes:
        return {"kind": "bytes", "text": f"{len(value)} bytes · {_cell(value)}"}
    if cls is bool or cls is _loaded("numpy", "bool_"):
        return {"kind": "boolean", "text": _cell(value)}
    if any(cls is t for t in (float, int, complex, decimal.Decimal)) or _numpy_scalar(
        cls
    ):
        return {"kind": "number", "text": _cell(value)}
    if any(cls is t for t in (dt.date, dt.datetime, dt.time, dt.timedelta)):
        return {"kind": "temporal", "text": _cell(value)}
    if any(
        cls is t
        for t in (
            pathlib.PosixPath,
            pathlib.WindowsPath,
            pathlib.PurePosixPath,
            pathlib.PureWindowsPath,
        )
    ):
        return {
            "kind": "path",
            "text": _clip(str(value), 1024),
            "columns": ["Part"],
            "count": len(value.parts),
            "offset": start,
            "rows": [[_clip(p)] for p in value.parts[start:end]],
        }
    if cls is _loaded("PIL.Image", "Image"):
        return _image(value)
    if _pint_type(cls, "Unit"):
        return {"kind": "unit", "text": _clip(str(value))}
    if _pint_type(cls, "Quantity"):
        return {
            "kind": "quantity",
            "text": f"{_cell(value.magnitude)} {_clip(str(value.units))}",
        }
    if cls is _loaded("rich.text", "Text"):
        return {"kind": "text", "text": _clip(value.plain, 8192)}
    if cls is _loaded("jinja2.environment", "Template"):
        blocks = [
            _clip(k)
            for k in islice(value.blocks, 24)
            if type(k) is str and not _hidden(k)
        ]
        return {
            "kind": "template",
            "text": "Template · " + (", ".join(blocks) or "no named blocks"),
        }
    if cls is _loaded("bs4", "BeautifulSoup") or cls is _loaded("bs4.element", "Tag"):
        children = value.contents
        rows = []
        for child in children[start:end]:
            if type(child) is _loaded("bs4.element", "Tag"):
                rows.append(["Element", _cell(child.name)])
            elif type(child) is _loaded("bs4.element", "NavigableString"):
                rows.append(["Text", str.__getitem__(child, slice(0, 160))])
        return _table(["Node", "Content"], rows, len(children), start)
    if cls is _loaded("pandas", "Series"):
        if _hidden(value.name):
            return {"kind": "opaque", "text": "Series · private column hidden"}
        page = value.iloc[start:end]
        return _table(
            ["Index", _cell(value.name)],
            [[_cell(i), _cell(v)] for i, v in page.items() if not _hidden(i)],
            len(value),
            start,
        )
    if cls is _loaded("pandas", "DataFrame"):
        fields = [
            (i, _cell(c)) for i, c in enumerate(value.columns[:24]) if not _hidden(c)
        ]
        rows = [
            [_cell(c) for c in row]
            for row in value.iloc[start:end, [i for i, _ in fields]].itertuples(
                index=False, name=None
            )
        ]
        return _table([c for _, c in fields], rows, len(value), start)
    if cls is _loaded("numpy", "ndarray"):
        return {
            "kind": "array",
            "text": f"Shape {value.shape} · {value.dtype.kind}",
            "columns": ["Index", "Value"],
            "count": value.size,
            "offset": start,
            "rows": [
                [str(i), _cell(c)]
                for i, c in enumerate(value.flat[start:end].tolist(), start)
            ],
        }
    if cls is list and value and all(type(row) is dict for row in value[:50]):
        columns = [c for c in islice(value[0], 24) if type(c) is str and not _hidden(c)]
        page = value[start:end]
        if all(
            type(r) is dict and len(r) <= 128 and all(type(k) is str for k in r)
            for r in page
        ):
            return _table(
                columns,
                [[_cell(row.get(c)) for c in columns] for row in page],
                len(value),
                start,
            )
    if (
        type(cls) is type
        and cls.__base__ is tuple
        and type(vars(cls).get("_fields")) is tuple
    ):
        names = vars(cls)["_fields"]
        if all(type(k) is str for k in names[:32]):
            value = dict(zip(names[:32], tuple.__iter__(value)))
    fields = _fields(value)
    if type(fields) is dict:
        value = fields
    if any(type(value) is t for t in (list, dict, tuple, set, frozenset, Counter)):
        tree = _tree(value, 4, [120], start=start, limit=limit)
        return {
            "kind": "tree",
            "text": _clip(_summary(tree), 4096),
            "tree": tree,
            "offset": start,
            "count": len(value),
            "columns": ["Key", "Value"],
            "rows": [[k, _clip(_summary(v))] for k, v in tree["items"]],
        }
    if cls is types.GeneratorType or any(
        "__next__" in type.__dict__["__dict__"].__get__(c)
        for c in type.__dict__["__mro__"].__get__(cls)
    ):
        return {"kind": "iterator", "text": f"{type_name(value)} · No items read"}
    if value is None:
        return {"kind": "none", "text": "None"}
    return {
        "kind": "opaque",
        "text": f"{type_name(value)} · Select a method to continue",
    }


def table_view(value, message):
    """Search and order bounded display cells, leaving the live object intact."""
    start = message.get("offset", 0)
    limit = message.get("limit", 20)
    if (
        type(start) is not int
        or type(limit) is not int
        or not (0 <= start <= 1_000_000 and 1 <= limit <= 50)
    ):
        raise ValueError("Choose a valid page.")
    preview = present(value, offset=start, limit=limit)
    if preview["kind"] != "table":
        return preview
    columns = preview["columns"]
    preview["all_columns"] = columns
    chosen = message.get("columns")
    if chosen is None:
        chosen = list(range(len(columns)))
    if (
        type(chosen) is not list
        or not all(type(i) is int and 0 <= i < len(columns) for i in chosen)
        or len(set(chosen)) != len(chosen)
    ):
        raise ValueError("Choose visible columns.")
    query = message.get("query", "")
    if type(query) is not str or len(query) > 256:
        raise ValueError("Use a short search.")
    sort = message.get("sort")
    if sort is not None and (type(sort) is not int or sort not in chosen):
        raise ValueError("Choose a visible sort column.")
    if query or sort is not None:
        count = preview["count"]
        rows = []
        needle = query.casefold()
        for offset in range(0, min(count, 1000), 50):
            page = present(value, offset=offset, limit=50)
            if page.get("columns") != columns:
                raise ValueError("Table shape changed.")
            for row in page["rows"]:
                if not needle or any(needle in row[i].casefold() for i in chosen):
                    rows.append(row)
        if sort is not None:

            def order(row):
                text = row[sort]
                try:
                    number = decimal.Decimal(text)
                except decimal.InvalidOperation:
                    pass
                else:
                    if number.is_finite():
                        return 0, number
                return 1, text.casefold()

            rows.sort(key=order, reverse=message.get("descending") is True)
        preview.update(
            count=len(rows), limited=count > 1000, rows=rows[start : start + limit]
        )
        preview["text"] = f"{len(rows)} matching rows" + (
            " · first 1,000 searched" if count > 1000 else ""
        )
    preview["columns"] = [columns[i] for i in chosen]
    preview["rows"] = [[row[i] for i in chosen] for row in preview["rows"]]
    return preview
