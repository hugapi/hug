"""One-call local projections. Public services always use _explorer_call directly."""

from ._explorer_call import _present, _stored
from ._presentation_objects import (
    _hidden,
    _image_type,
    _loaded,
    _local_text,
    _pint_type,
    present,
)

# Text is part of the public Python API of these specific value types.
_TEXT = (
    ("packaging.requirements", "Requirement"),
    ("packaging.specifiers", "Specifier"),
    ("packaging.specifiers", "SpecifierSet"),
    ("pendulum", "Time"),
    ("rich.style", "Style"),
)


# Paired elements only. No active content, attributes, or parser-specific void tags.
_TEXT_TAGS = frozenset(
    [
        "article",
        "section",
        "div",
        "span",
        "p",
        "strong",
        "em",
        "b",
        "i",
        "code",
        "pre",
        "blockquote",
        "ul",
        "ol",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
    ]
)


def _fragment(root):
    """Normalize simple text markup without invoking a formatter or reading attributes."""
    from html import escape

    document = _loaded("bs4", "BeautifulSoup")
    tag = _loaded("bs4.element", "Tag")
    text = _loaded("bs4.element", "NavigableString")
    attributes = _loaded("bs4.element", "AttributeDict")
    parts = []
    nodes = 128
    remaining = 4096

    def add(piece):
        nonlocal remaining
        remaining -= len(piece)
        if remaining < 0:
            raise ValueError
        parts.append(piece)

    def visit(node, depth):
        nonlocal nodes
        nodes -= 1
        if depth > 8 or nodes < 0:
            raise ValueError
        if type(node) is text:
            if str.__len__(node) > remaining:
                raise ValueError
            add(escape(str.__str__(node), quote=False))
            return
        if type(node) is not tag and (depth or type(node) is not document):
            raise ValueError
        attrs = _stored(node, "attrs")
        if type(attrs) is not dict and type(attrs) is not attributes:
            raise ValueError
        if dict.__len__(attrs):
            raise ValueError
        children = _stored(node, "contents")
        if type(children) is not list or len(children) > nodes:
            raise ValueError
        if type(node) is tag:
            name = _stored(node, "name")
            if type(name) is not str or len(name) > 16 or name not in _TEXT_TAGS:
                raise ValueError
            add(f"<{name}>")
        for child in children:
            visit(child, depth + 1)
        if type(node) is tag:
            add(f"</{name}>")

    try:
        visit(root, 0)
    except (AttributeError, ValueError):
        return None
    return "".join(parts)


def local_result(value):
    """Choose a bounded, useful local value without probing arbitrary protocols."""
    cls = type(value)
    text = _local_text(value)
    if text is not None:
        return _present(text)
    if _image_type(cls):
        preview = present(value)
        if "png" in preview:
            reply = _present([value.mode, value.size, value.getpixel((0, 0))])
            reply["display"] = (
                preview["text"] + " · top-left pixel " + str(reply["result"][2])
            )
            reply["preview"] = preview
            return reply
    if cls is _loaded("pandas", "DataFrame"):
        if (
            len(value) <= 50
            and 0 < len(value.columns) <= 24
            and value.columns.is_unique
            and all(type(c) is str and not _hidden(c) for c in value.columns)
        ):
            return _present(value.to_dict(orient="list"))
        return {"display": present(value)["text"], "result": None, "truncated": True}
    if cls is _loaded("pandas", "Series"):
        if _hidden(value.name) or any(_hidden(key) for key in value.index[:51]):
            return {
                "display": "Series · private values hidden",
                "result": None,
                "truncated": True,
            }
        reply = _present(value.iloc[:51].tolist())
        if len(value) > 51:
            reply["truncated"] = True
        return reply
    if cls is _loaded("rich.text", "Text"):
        return _present(value.plain)
    if cls is _loaded("rich.color", "Color"):
        return _present(value.name)
    if cls is _loaded("bs4", "BeautifulSoup") or cls is _loaded("bs4.element", "Tag"):
        fragment = _fragment(value)
        if fragment is not None:
            return _present(fragment)
    if cls is _loaded("bs4.dammit", "UnicodeDammit"):
        return _present(value.unicode_markup)
    if cls is _loaded("markupsafe", "Markup"):
        return _present(str.__str__(value))
    if cls is _loaded("pydantic.types", "ByteSize"):
        return _present(int.__int__(value))
    if (
        _pint_type(cls, "Unit")
        or _pint_type(cls, "Quantity")
        or any(cls is _loaded(module, name) for module, name in _TEXT)
    ):
        return _present(str(value))
    return _present(value)
