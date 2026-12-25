"""Export a trusted runtime registry without invoking any application handlers."""

import inspect
import json
import os
import sys
from contextlib import redirect_stdout
from dataclasses import is_dataclass
from datetime import datetime
from types import NoneType, UnionType
from typing import Annotated, Union, get_args, get_origin

from ._projection import _public_hints, _selection


def _shape(annotation, include):
    """Follow projection's public field selection. Opaque output stays unknown."""
    paths = []

    def visit(hint, selected=None, parents=(), prefix=""):
        if len(parents) > 32 or len(paths) > 4096:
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
            paths.append(path)
            if not visit(child, None, (*parents, hint), path + "."):
                return None
        return "record"

    kind = visit(annotation, _selection(annotation, include))
    return (kind, sorted(paths)) if kind else (None, None)


def _describe(fn, entry, handler, sensitive):
    signature = inspect.signature(fn, eval_str=True)
    _, _, _, fields = handler(
        fn, signature, "command" if entry.kind == "cli" else "dev", entry, None
    )
    inputs = []
    for name, kind, choices, default, _ in fields:
        required = (
            signature.parameters[name].default is inspect.Parameter.empty
            and name not in entry.defaults
        )
        choice = kind == "str" and bool(choices)
        safe_default = None
        if not required and not sensitive(name):
            if type(default) in (int, float, bool) or default is None:
                safe_default = repr(default)
            elif choice:
                safe_default = default
        inputs.append(
            {
                "name": name,
                "type": "choices" if choice else kind,
                "required": required,
                "choices": choices if choice else [],
                "default": safe_default,
            }
        )
    kind, paths = (
        (None, None)
        if entry.kind == "page"
        else _shape(signature.return_annotation, entry.include)
    )
    return {
        "kind": entry.kind,
        "name": entry.name,
        "function": fn.__name__,
        "line": entry.line,
        "inputs": inputs,
        "output_kind": kind,
        "output": paths,
        "providers": len(entry.provide),
    }


def export(path, name, load, select, handler, sensitive):
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink):
            entries = select(load(path), "runtime", name)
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
            {"version": 1, "evidence": "runtime", "bindings": bindings}, sort_keys=True
        )
    )
    return 0
