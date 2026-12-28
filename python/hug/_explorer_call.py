"""Run one reviewed operation with data-only arguments in a fresh interpreter.

This module runs by file path under -I -S. Keep imports standard-library only.
The process limits bound resource use. They are not an authorization boundary.
"""

import importlib
import importlib.util
import json
import math
import sys
from collections.abc import Iterator
from itertools import islice

if __package__:
    from ._eligibility import permitted
else:
    # -I -S omits the worker directory. Load only the sibling policy.
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from _eligibility import permitted
    finally:
        sys.path.pop(0)


def _convert(field, raw):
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


def _arguments(fields, values, prefix=""):
    args, kwargs = [], {}
    gap = False
    for field in fields:
        key = field["name"]
        if key.startswith("new.") != bool(prefix):
            continue
        name = key.removeprefix(prefix)
        kind = field["kind"]
        raw = values.get(key, "")
        if raw == "" and not field["required"]:
            if kind in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
                gap = True
            continue
        if key not in values or (
            not raw and field["control"] in ("integer", "number", "json", "boolean")
        ):
            raise ValueError(f"{key} is required.")
        try:
            value = _convert(field, raw)
        except ValueError as exc:
            raise ValueError(f"{key} — {exc}") from None
        if kind == "VAR_POSITIONAL":
            if not isinstance(value, list) or gap:
                raise ValueError(f"{key} needs a JSON array and all earlier arguments.")
            args.extend(value)
        elif kind == "VAR_KEYWORD":
            if not isinstance(value, dict) or kwargs.keys() & value.keys():
                raise ValueError(f"{key} needs a JSON object with distinct keys.")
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
            args, kwargs = _arguments(fields, values, "new.")
            fn = fn(*args, **kwargs)
        fn = getattr(fn, member)
        if form["kind"] == "property":
            return fn
    args, kwargs = _arguments(fields, values)
    return fn(*args, **kwargs)


def _present(value):
    budget = 256
    truncated = False

    def visit(obj, depth=0):
        nonlocal budget, truncated
        budget -= 1
        if depth > 6 or budget < 0:
            truncated = True
            return "…"
        if obj is None or isinstance(obj, (bool, int)):
            return obj
        if isinstance(obj, float) and math.isfinite(obj):
            return obj
        if isinstance(obj, dict):
            result = {}
            for key, item in obj.items():
                if budget <= 0 or len(result) >= 50:
                    truncated = True
                    break
                label = str(key)
                if len(label) > 256:
                    label = label[:256] + "…"
                    truncated = True
                if label in result:
                    truncated = True
                    continue
                result[label] = visit(item, depth + 1)
            return result
        if isinstance(obj, (list, tuple, set, frozenset, Iterator)):
            result = []
            for item in islice(obj, 51):
                if budget <= 0 or len(result) == 50:
                    truncated = True
                    break
                result.append(visit(item, depth + 1))
            return result
        text = str(obj)
        if len(text) > 4096:
            truncated = True
            return text[:4096] + "…"
        return text

    result = visit(value)
    display = (
        result
        if isinstance(result, str)
        else str(result)
        if isinstance(result, bool) or result is None
        else json.dumps(result, ensure_ascii=False, indent=2)
    )
    return {"result": result, "display": display, "truncated": truncated}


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
