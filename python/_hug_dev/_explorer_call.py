"""Run one reviewed operation with data-only arguments in a fresh interpreter.

This module runs by file path under -I -S. Keep imports standard-library only.
The process limits bound resource use. They are not an authorization boundary.
"""

import dataclasses
import importlib
import importlib.util
import json
import math
import re
import sys
import types

if __package__:
    from hug._sensitive import _sensitive

    from ._eligibility import (
        _CHANGED_ARGUMENTS,
        permitted,
        receiver_result,
        validate_inputs,
    )
    from ._stdlib_inputs import convert_input
else:
    # -I -S omits the worker directory. Load the sibling policy and sensitive-name check.
    from pathlib import Path

    # The parent passes the folder of the core, which has the sensitive names.
    sys.path[:0] = [str(Path(__file__).resolve().parent), sys.argv[1]]
    try:
        from _eligibility import (
            _CHANGED_ARGUMENTS,
            permitted,
            receiver_result,
            validate_inputs,
        )
        from _sensitive import _sensitive
        from _stdlib_inputs import convert_input
    finally:
        del sys.path[:2]


def _convert(field, raw):
    if __package__ and "typed_dict" in field:
        from ._typed_dict import convert

        return convert(raw, field["typed_dict"])
    control = field["control"]
    if control == "choice":
        if raw not in field["choices"]:
            raise ValueError("choose one of the listed values")
        return raw
    if control == "text":
        return raw
    if control == "utf8":
        return raw.encode("utf-8")
    if control == "integer":
        try:
            return int(raw)
        except ValueError:
            raise ValueError("enter an integer") from None
    if control == "number":
        try:
            value = float(raw)
        except ValueError:
            raise ValueError("enter a number") from None
        if not math.isfinite(value):
            raise ValueError("enter a finite number")
        return value
    if control == "boolean":
        if raw.lower() not in ("true", "false"):
            raise ValueError("choose true or false")
        return raw.lower() == "true"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        if control == "auto":
            return raw
        raise ValueError("enter JSON, for example [1, 2, 3]") from None


def _arguments(fields, values, prefix="", *, operation=None):
    args, kwargs = [], {}
    gap = False
    for field in fields:
        key = field["name"]
        if key.startswith("new.") != bool(prefix):
            continue
        name = key.removeprefix(prefix)
        kind = field["kind"]
        if key not in values:
            if field["required"]:
                raise ValueError(f"{key} is required.")
            if kind in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
                gap = True
            continue
        raw = values[key]
        if raw == "" and field["control"] in ("integer", "number", "json", "boolean"):
            raise ValueError(f"{key} is required.")
        try:
            value = None if raw is None else _convert(field, raw)
            if raw is not None and operation is not None:
                value = convert_input(*operation, key, value)
        except ValueError as exc:
            raise ValueError(f"{key} — {exc}") from None
        if kind == "VAR_POSITIONAL":
            if not isinstance(value, list) or gap:
                raise ValueError(f"{key} needs a JSON array and all earlier arguments.")
            args.extend(value)
        elif kind == "VAR_KEYWORD":
            if not isinstance(value, dict) or kwargs.keys() & value.keys():
                raise ValueError(f"{key} needs a JSON object with distinct keys.")
            # An omitted named object must not enter unvalidated via **kwargs.
            if any(
                "typed_dict" in other
                and other["name"].startswith("new.") == bool(prefix)
                and other["name"].removeprefix(prefix) in value
                for other in fields
            ):
                raise ValueError("Supply TypedDict inputs through their named fields.")
            kwargs.update(value)
        elif kind == "KEYWORD_ONLY" or (gap and kind == "POSITIONAL_OR_KEYWORD"):
            kwargs[name] = value
        elif gap:
            raise ValueError(f"Fill the earlier positional inputs before {key}.")
        else:
            args.append(value)
    return args, kwargs


def _invoke(module, origin, form, values):
    name = form["name"]
    if not permitted(module, name):
        raise ValueError("This operation is available for browsing only.")
    validate_inputs(module, name, values)
    spec = importlib.util.find_spec(module)
    if spec is None or spec.origin != origin:
        raise ValueError("The library origin changed. Reopen the explorer.")
    library = importlib.import_module(module)
    root, _, member = name.partition(".")
    fn = getattr(library, root)
    fields = form["parameters"]
    if member:
        if not isinstance(fn, type):
            raise ValueError("The selected class is unavailable.")
        if form["kind"] in ("method", "property"):
            args, kwargs = _arguments(fields, values, "new.", operation=(module, name))
            receiver = fn(*args, **kwargs)
            fn = receiver
        fn = getattr(fn, member)
        if form["kind"] == "property":
            return fn
    args, kwargs = _arguments(fields, values, operation=(module, name))
    result = fn(*args, **kwargs)
    if argument := _CHANGED_ARGUMENTS.get((module, name)):
        return {"return_value": result, argument: args[0]}
    if projection := receiver_result(module, name):
        state = dict(receiver) if projection == "mapping" else list(receiver)
        return {"return_value": result, "receiver": state}
    return result


def _declared(cls, name):
    # Bypass both instance and metaclass hooks, including a shadowed __dict__.
    for base in type.__dict__["__mro__"].__get__(cls):
        namespace = type.__dict__["__dict__"].__get__(base)
        if name in namespace:
            return namespace[name]
    return None


def _hidden(name):
    return (
        name.startswith("_")
        or _sensitive(name)
        or re.search(
            r"authorization|cookie|private[_-]?key|api-key", name, re.IGNORECASE
        )
    )


def _stored(obj, name):
    """Read only Python slots and stored values, never properties or defaults."""
    slot = _declared(type(obj), name)
    if type(slot) is types.MemberDescriptorType and slot.__name__ == name:
        return slot.__get__(obj)
    if slot is not None and _declared(type(slot), "__get__") is not None:
        raise AttributeError(name)
    storage = _declared(type(obj), "__dict__")
    if type(storage) is types.GetSetDescriptorType and storage.__name__ == "__dict__":
        values = storage.__get__(obj)
        if type(values) is dict and name in values:
            return values[name]
    raise AttributeError(name)


def _loaded_type(cls, module, name):
    loaded = sys.modules.get(module)
    return type(loaded) is types.ModuleType and vars(loaded).get(name) is cls


def _pint_type(cls, name):
    # A registry creates its own Quantity and Unit classes. Require the
    # registry's actual declaration, never an arbitrary user subclass.
    module = sys.modules.get("pint.registry")
    if type(module) is not types.ModuleType:
        return False
    base = vars(module).get(name)
    if cls is base:
        return True
    if base is None or type(cls) is not type(base):
        return False
    namespace = type.__dict__["__dict__"].__get__(cls)
    registry = namespace.get("_REGISTRY")
    return (
        _loaded_type(type(registry), "pint.registry", "UnitRegistry")
        and vars(registry).get(name) is cls
        and any(c is base for c in type.__dict__["__mro__"].__get__(cls))
    )


def _scalar_quantity(value):
    # Parsing a quantity string creates a registry-specific class. Project
    # only a numeric magnitude and one literal unit, without invoking a
    # registry formatter or stringifying arbitrary user objects.
    try:
        magnitude = _stored(value, "_magnitude")
        units = _stored(value, "_units")
        if not _loaded_type(type(units), "pint.util", "UnitsContainer"):
            return None
        powers = _stored(units, "_d")
    except AttributeError:
        return None
    if (
        not _loaded_type(type(powers), "pint.util", "udict")
        or dict.__len__(powers) != 1
    ):
        return None
    unit, power = next(iter(dict.items(powers)))
    if (
        type(unit) is str
        and len(unit) <= 128
        and unit.isidentifier()
        and type(power) is int
        and power == 1
        and (
            type(magnitude) is int
            and magnitude.bit_length() <= 2048
            or type(magnitude) is float
            and math.isfinite(magnitude)
        )
    ):
        return f"{magnitude} {unit}"
    return None


# Keep scalar text formats used by existing callers. Match exact identities
# already in memory, never import providers or opt in arbitrary subclasses.
_TEXT_TYPES = (
    ("datetime", "date"),
    ("datetime", "time"),
    ("datetime", "datetime"),
    ("datetime", "timedelta"),
    ("fractions", "Fraction"),
    ("uuid", "UUID"),
    ("pathlib", "PurePosixPath"),
    ("pathlib", "PureWindowsPath"),
    ("packaging.version", "Version"),
    ("babel.core", "Locale"),
    ("pydantic.networks", "HttpUrl"),
    ("pydantic.networks", "AnyUrl"),
    ("pandas", "Timestamp"),
    ("pint.registry", "Unit"),
    ("pendulum.date", "Date"),
    ("pendulum.datetime", "DateTime"),
    ("pendulum.duration", "Duration"),
)


def _visible_field(field):
    if type(field) is dataclasses.Field:
        return field.repr is True
    # Only read Pydantic v2 metadata already loaded by the selected operation.
    # Never run a serializer, computed field or exclusion callback.
    if not _loaded_type(type(field), "pydantic.fields", "FieldInfo"):
        return False
    return (
        field.repr is True
        and field.exclude is not True
        and getattr(field, "exclude_if", None) is None
        and all(
            alias is None
            or (type(alias) is str and len(alias) <= 256 and not _hidden(alias))
            for alias in (field.alias, field.serialization_alias)
        )
    )


def _present(value):
    budget = 256
    remaining = 16384
    truncated = False
    projected_keys = False
    iterator_preview = False

    def clip(text, limit=4096):
        nonlocal remaining, truncated
        size = min(remaining, limit)
        remaining -= min(size, str.__len__(text))
        if str.__len__(text) > size:
            truncated = True
            return str.__getitem__(text, slice(size)) + "…"
        return str.__getitem__(text, slice(size))

    def mapping(items, depth, model=None):
        nonlocal truncated, projected_keys
        result = {}
        for index, (key, item) in enumerate(items):
            if index >= 50 or budget <= 0 or remaining <= 0:
                truncated = True
                break
            if type(key) is str:
                label = clip(key, 256)
                if len(key) > 1024 or _hidden(key):
                    truncated = True
                    continue
            elif model is None and (
                key is None
                or type(key) is bool
                or type(key) is float
                or (type(key) is int and key.bit_length() <= 800)
            ):
                # Even a unique text label loses the original key type.
                projected_keys = True
                truncated = True
                label = clip(str(key), 256)
            else:
                truncated = True
                continue
            if label in result:
                truncated = True
                continue
            if model is not None:
                try:
                    if (
                        type(item) is dataclasses.Field
                        and item._field_type is not dataclasses._FIELD
                    ):
                        continue
                    if not _visible_field(item):
                        truncated = True
                        continue
                    item = _stored(model, key)
                except (AttributeError, TypeError):
                    truncated = True
                    continue
            result[label] = visit(item, depth + 1)
        return result

    def sequence(items, depth, *, iterator=False):
        nonlocal truncated, iterator_preview
        result = []
        while True:
            try:
                item = next(items)
            except StopIteration:
                break
            if budget <= 0 or remaining <= 0 or len(result) == 50:
                truncated = True
                if iterator and depth == 0:
                    iterator_preview = True
                break
            result.append(visit(item, depth + 1))
        return result

    def visit(obj, depth=0):
        nonlocal budget, truncated
        budget -= 1
        if depth > 6 or budget < 0:
            truncated = True
            return "…"
        cls = type(obj)
        if obj is None or cls is bool:
            return obj
        if issubclass(cls, int):
            if int.bit_length(obj) > 2048:
                truncated = True
                return "<large integer>"
            return int.__int__(obj)
        if issubclass(cls, float):
            number = float.__float__(obj)
            return number if math.isfinite(number) else str(number)
        if (
            issubclass(cls, str)
            and _declared(cls, "__str__") is str.__str__
            and _declared(cls, "__repr__") is str.__repr__
        ):
            return clip(obj)
        if cls is bytes or cls is bytearray:
            if len(obj) > 1024:
                truncated = True
                return clip(str(obj[:1024]) + "…")
            return clip(str(obj))
        if issubclass(cls, (str, bytes, bytearray)):
            truncated = True
            return "<opaque text or bytes>"
        params = _declared(cls, "__dataclass_params__")
        if type(params) is dataclasses._DataclassParams and params.repr is False:
            truncated = True
            return "<hidden record>"
        if issubclass(cls, dict):
            return mapping(dict.items(obj), depth)
        if issubclass(cls, tuple):
            names = _declared(cls, "_fields")
            if type(names) is tuple and (
                len(names) > 50
                or any(type(n) is not str or len(n) > 256 or _hidden(n) for n in names)
            ):
                truncated = True
                return "<restricted tuple>"
            return sequence(tuple.__iter__(obj), depth)
        for container in (list, set, frozenset):
            if issubclass(cls, container):
                return sequence(container.__iter__(obj), depth)
        for marker in ("__pydantic_fields__", "__dataclass_fields__"):
            fields = _declared(cls, marker)
            if type(fields) is dict:
                return mapping(fields.items(), depth, obj)
        advance = _declared(cls, "__next__")
        if _declared(cls, "__iter__") is not None and (
            type(advance) is types.FunctionType
            or type(advance) is types.WrapperDescriptorType
        ):
            return sequence(obj, depth, iterator=True)

        name = str.__getitem__(type.__dict__["__name__"].__get__(cls), slice(128))
        # Never request a Python-defined buffer. Even a zero-byte view can
        # represent millions of empty lists, so bound every prefix product.
        if (
            sys.version_info < (3, 12)
            or type(_declared(cls, "__buffer__")) is types.WrapperDescriptorType
        ):
            try:
                with memoryview(obj) as view:
                    if view.format in "bBhHiIlLqQfd?" and len(view.format) == 1:
                        if (
                            view.ndim <= 4
                            and view.nbytes <= 16384
                            and all(size <= 256 for size in view.shape)
                            and math.prod(max(1, size) for size in view.shape) <= 4096
                        ):
                            return visit(view.tolist(), depth)
                        truncated = True
                        return clip(f"{name} · shape {view.shape}")
            except (TypeError, ValueError, NotImplementedError, BufferError):
                pass
        if _loaded_type(cls, "decimal", "Decimal"):
            # CPython stores large coefficients out of line and includes
            # their allocation in the decimal's own size.
            if obj.__sizeof__() > 4096:
                truncated = True
                return "<large decimal>"
            return clip(str(obj))
        if cls is complex or any(_loaded_type(cls, *pair) for pair in _TEXT_TYPES):
            return clip(str(obj))
        if _pint_type(cls, "Quantity"):
            text = _scalar_quantity(obj)
            if text is not None:
                return clip(text)
        if __name__ == "__main__":
            # The isolated stdlib worker permits only reviewed operations.
            return clip(re.sub(r" at 0x[0-9a-fA-F]+>", ">", str(obj)))
        truncated = True
        return clip(f"<{name}>")

    result = visit(value)
    display = (
        result
        if isinstance(result, str)
        else str(result)
        if isinstance(result, bool) or result is None
        else json.dumps(result, ensure_ascii=False, indent=2)
    )
    reply = {"result": result, "display": display, "truncated": truncated}
    if iterator_preview:
        reply["iterator_preview"] = True
    if projected_keys:
        reply["guidance"] = (
            "This preview shows dictionary keys as text. "
            "Original key types are lost, so reuse is unavailable."
        )
    if type(value) is bytes or type(value) is bytearray:
        reply["bytes"] = {"length": len(value), "hex": value[:1024].hex()}
        try:
            reply["bytes"]["utf8"] = value[:1024].decode("utf-8")
        except UnicodeDecodeError:
            pass
    return reply


def main():
    if sys.platform.startswith("linux"):
        import resource

        for key, limit in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 3)):
            _, hard = resource.getrlimit(key)
            resource.setrlimit(key, (limit if hard == -1 else min(limit, hard), hard))
    try:
        response = _present(_invoke(*json.load(sys.stdin)))
        encoded = json.dumps(response, allow_nan=False)
    except Exception as exc:  # noqa: BLE001 - report errors at the call boundary
        encoded = json.dumps({"error": f"{type(exc).__name__}: {str(exc)[:400]}"})
    print(encoded)


if __name__ == "__main__":
    main()
