"""One-call local projections. Public services always use _explorer_call directly."""

from ._explorer_call import _present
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
