"""What an AI client may send for a number or a switch.

Models often write "2" for 2. MCP servers accept that, so this does too, unless
the application asks for strict_input_validation. Every rule of the function
still applies to the converted value.
"""

import re
from math import isfinite

_WHOLE = re.compile(r"[+-]?[0-9]+(?:_[0-9]+)*(?:\.0+)?")
_WORDS = dict.fromkeys(("1", "on", "t", "true", "y", "yes"), True)
_WORDS |= dict.fromkeys(("0", "off", "f", "false", "n", "no"), False)
NAMES = {"int": "integer", "float": "number", "bool": "boolean"}


def _integer(value):
    if type(value) is str and _WHOLE.fullmatch(value.strip()):
        return int(value.strip().partition(".")[0])
    if type(value) in (int, bool) or type(value) is float and value.is_integer():
        return int(value)
    raise ValueError


def _number(value):
    if type(value) is str and value.isascii() or type(value) in (int, float, bool):
        value = float(value)
        if isfinite(value):
            return value
    raise ValueError


def _switch(value):
    if type(value) is bool:
        return value
    if type(value) is str and value.lower() in _WORDS:
        return _WORDS[value.lower()]
    if type(value) in (int, float) and value in (0, 1):
        return bool(value)
    raise ValueError


_READ = {"int": _integer, "float": _number, "bool": _switch}


def convert(inputs, values):
    """Return the values in their own type, or the first that has no reading."""
    found = dict(values)
    for name, item in inputs.items():
        value, read = values.get(name), _READ.get(item["kind"])
        if value is None or read is None or item.get("choices"):
            continue
        many = item.get("many")
        try:
            if many and type(value) is not list:
                raise ValueError
            found[name] = [read(part) for part in value] if many else read(value)
        except (ValueError, OverflowError):
            wanted = "list" if many else NAMES[item["kind"]]
            return None, f"Invalid {name}: Input should be a valid {wanted}."
    return found, ""


def strictly(inputs, values):
    """Whether each number and switch has its own type already."""
    for name, item in inputs.items():
        value = values.get(name)
        if name not in values or value is None and item.get("nullable"):
            continue
        parts = value if item.get("many") and type(value) is list else [value]
        if item.get("many") and type(value) is not list:
            return False
        for part in parts:
            right = {
                "int": type(part) is int or (type(part) is float and part.is_integer()),
                "float": type(part) in (int, float),
                "bool": type(part) is bool,
            }.get(item["kind"], type(part) is str)
            if item.get("choices"):
                right = part in item["choices"]
            if not right:
                return False
    return True
