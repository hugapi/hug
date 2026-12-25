"""Export a trusted runtime registry without invoking any application handlers."""

import json
import os
import sys
from contextlib import redirect_stdout
from dataclasses import is_dataclass
from datetime import datetime
from types import NoneType, UnionType
from typing import Annotated, Union, get_args, get_origin

from ._lifespan import registered
from ._projection import _public_hints, _selection, planning
from ._signatures import signature as resolved_signature


def _shape(annotation, include):
    """Follow projection's public field selection. Opaque output stays unknown."""
    types = {}

    def visit(hint, selected=None, parents=(), prefix=""):
        if len(parents) > 32 or len(types) >= 4096:
            return None
        origin, args = get_origin(hint), get_args(hint)
        if origin is Annotated:
            return visit(args[0], selected, parents, prefix)
        if origin in (Union, UnionType) and len(args) == 2 and NoneType in args:
            item = visit(
                next(a for a in args if a is not NoneType), selected, parents, prefix
            )
            return f"optional[{item}]" if item else None
        if origin is list and len(args) == 1:
            item = visit(args[0], selected, parents, prefix)
            return f"list[{item}]" if item else None
        if hint is None or hint is NoneType:
            return "NoneType"
        if hint in (str, int, bool, float, datetime):
            return hint.__name__
        if not isinstance(hint, type) or not is_dataclass(hint) or hint in parents:
            return None
        for field, child in _public_hints(hint, "result", selected):
            path = prefix + field
            types[path] = visit(child, None, (*parents, hint), path + ".")
            if not types[path]:
                return None
        return "record"

    kind = visit(annotation, _selection(annotation, include))
    return (kind, types) if kind else (None, None)


def _describe(fn, entry, handler, sensitive):
    signature = resolved_signature(fn)
    _, _, _, fields = handler(
        fn, signature, "command" if entry.kind == "cli" else "dev", entry, None
    )
    inputs = []
    for name, kind, choices, default, _, nullable, required in fields:
        choice = kind == "str" and bool(choices)
        safe_default = None
        hidden = sensitive(name)
        if not required and not hidden:
            if type(default) in (int, float, bool) or default is None:
                safe_default = repr(default)
            elif choice:
                safe_default = default
        label = "choices" if choice else kind
        inputs.append(
            {
                "name": name,
                "type": f"optional[{label}]" if nullable else label,
                "required": required,
                "choices": (None if hidden else choices) if choice else [],
                "default": safe_default,
            }
        )
    annotation = signature.return_annotation
    if entry.kind == "stream":
        from ._streams import item_type

        # The wire contract describes a single NDJSON line. Switching the
        # producer between sync and async leaves this projection unchanged.
        annotation = item_type(annotation)
    kind, types = (
        (None, None) if entry.kind == "page" else _shape(annotation, entry.include)
    )
    binding = {
        "kind": entry.kind,
        "name": entry.name,
        "function": fn.__name__,
        "line": entry.line,
        "inputs": inputs,
        "output_kind": kind,
        "output": sorted(types) if types is not None else None,
        "providers": len(entry.provide),
    }
    if types:
        binding["output_types"] = types
    if entry.timeout_ms is not None:
        binding["timeout_ms"] = entry.timeout_ms
    return binding


@planning()
def export(path, name, load, select, handler, sensitive):
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink):
            module = load(path)
            entries = select(module, "runtime", name)
            lifespans = len(registered(module))
            bindings = [
                _describe(fn, entry, handler, sensitive) for fn, entry in entries
            ]
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - application exceptions may contain values
        print(
            f"Cannot inspect registrations ({type(exc).__name__}). Try hug check --runtime {path.name}",
            file=sys.stderr,
        )
        return 1
    bindings.sort(key=lambda item: (item["kind"], item["name"]))
    print(
        json.dumps(
            {
                "version": 1,
                "evidence": "runtime",
                "bindings": bindings,
                "lifespans": lifespans,
            },
            sort_keys=True,
        )
    )
    return 0
