"""Export a trusted runtime registry without invoking any application handlers."""

import json
import os
import re
import sys
from contextlib import redirect_stdout
from dataclasses import is_dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import EnumType
from pathlib import Path
from types import NoneType, UnionType
from typing import Annotated, Literal, Union, get_args, get_origin
from uuid import UUID

from hug._meaning import Page

from ._invariants import control, requirements
from ._lifespan import registered
from ._models import is_model, wire_name
from ._postconditions import guarantees
from ._projection import _public_hints, _selection, planning
from ._record_rules import bounds, result_bounds
from ._registry import prepare_site, with_automatic_heads
from ._signatures import signature as resolved_signature

_SCALARS = {
    UUID: {"type": "string", "format": "uuid"},
    Decimal: {"type": "string", "format": "decimal"},
    Path: {"type": "string"},
    str: {"type": "string"},
    int: {"type": "integer", "format": "int64"},
    float: {"type": "number", "format": "double"},
    bool: {"type": "boolean"},
    date: {"type": "string", "format": "date"},
    time: {"type": "string", "description": "Local wall time without an offset"},
    datetime: {
        "type": "string",
        "description": "ISO datetime with optional UTC offset",
    },
    NoneType: {"type": "null"},
}


def _shape(
    annotation,
    include,
    *,
    for_openapi=False,
    choices=False,
    exclude_unset=False,
    mcp=False,
):
    """Describe selected fields once for both diff and response schemas."""
    from ._marshmallow import is_schema, plan
    from .types import result_type

    annotation = result_type(annotation)
    if is_schema(annotation):
        _selection(annotation, include)
        schema, _ = plan(annotation, output=True)
        return ("list[record]" if annotation.many else "record"), None, schema
    recursive = {}
    names = {}
    types = {}
    # Runtime diff has no vocabulary for positions or arbitrary mapping keys.
    # Only the public schema needs to descend into these containers.
    remaining = 4096

    def visit(hint, selected=None, parents=(), prefix=""):
        nonlocal remaining
        from ._record_rules import normalize_optional

        hint = normalize_optional(hint)
        remaining -= 1
        if len(parents) > 32 or len(types) >= 4096 or (for_openapi and remaining < 0):
            return None, {}
        if is_schema(hint):
            _selection(hint, selected)
            schema, _ = plan(hint, output=True)
            return ("list[record]" if hint.many else "record"), schema
        origin, args = get_origin(hint), get_args(hint)
        from datetime import timedelta

        from ._models import public_fields, root_model

        if root_model(hint):
            return visit(public_fields(hint)["root"], selected, parents, prefix)
        if hint is timedelta:
            return "str", {"type": "string", "format": "duration"}
        if origin is Literal and args and all(type(a) is bool for a in args):
            return "bool", {"type": "boolean", "enum": list(args)}
        if origin is Literal and args and all(type(a) is int for a in args):
            return "int", {"type": "integer", "enum": list(args)}
        if origin is set and args:
            return "list", {
                "type": "array",
                "uniqueItems": True,
                "items": visit(args[0], None, parents, prefix)[1],
            }
        if origin in (Union, UnionType) and not (len(args) == 2 and NoneType in args):
            return "union", {
                "anyOf": [visit(a, None, parents, prefix)[1] for a in args]
            }
        if origin is Annotated:
            from hug._prose import help_text, without_help

            bare = without_help(hint)
            if bare is not hint:
                kind, schema = visit(bare, selected, parents, prefix)
                if for_openapi and (text := help_text(hint)):
                    schema = {**schema, "description": text}
                return kind, schema
            if get_origin(args[0]) in (list, set):
                from ._models import array_limits

                kind, schema = visit(args[0], selected, parents, prefix)
                return kind, {**schema, **array_limits(args[1:])}
            rule = bounds(args[0], args[1:], "result")
            kind, schema = visit(args[0], selected, parents, prefix)
            return kind, json.loads(rule[0].schema()) if rule else schema
        if origin in (Union, UnionType) and len(args) == 2 and NoneType in args:
            item, schema = visit(
                next(a for a in args if a is not NoneType), selected, parents, prefix
            )
            return (
                (f"optional[{item}]", {"anyOf": [schema, {"type": "null"}]})
                if item
                else (None, {})
            )
        if (
            not for_openapi
            and origin is tuple
            and len(args) == 2
            and args[1] is Ellipsis
            and args[0] in (int, float, bool, str)
        ):
            return f"tuple[{args[0].__name__}, ...]", {
                "type": "array",
                "items": _SCALARS[args[0]],
            }
        if origin is list and len(args) == 1:
            item, schema = visit(args[0], selected, parents, prefix)
            return (
                (f"list[{item}]", {"type": "array", "items": schema})
                if item
                else (None, {})
            )
        if for_openapi and origin is dict and len(args) == 2 and args[0] is str:
            return "dict", {
                "type": "object",
                "propertyNames": {"not": {"pattern": "^_"}},
                "additionalProperties": visit(args[1], None, parents, prefix)[1],
            }
        if (
            for_openapi
            and origin is tuple
            and getattr(hint, "__args__", None) is not None
        ):
            if len(args) == 2 and args[1] is Ellipsis:
                return "tuple", {
                    "type": "array",
                    "items": visit(args[0], None, parents, prefix)[1],
                }
            schema = {"type": "array", "minItems": len(args), "maxItems": len(args)}
            if args:
                schema["prefixItems"] = [
                    visit(arg, None, parents, prefix)[1] for arg in args
                ]
            return "tuple", schema
        if hint is None:
            hint = NoneType
        if isinstance(hint, EnumType) or (
            origin is Literal and args and all(type(value) is str for value in args)
        ):
            if for_openapi or choices:
                from ._enums import Choices

                values = (
                    Choices(hint, "result").members
                    if isinstance(hint, EnumType)
                    else args
                )
                return "str", {"type": "string", "enum": list(values)}
            return "str", _SCALARS[str]
        if isinstance(hint, type) and hint in _SCALARS:
            if mcp and hint in (time, datetime):
                return hint.__name__, {
                    **_SCALARS[hint],
                    "format": "time" if hint is time else "date-time",
                }
            return hint.__name__, _SCALARS[hint]
        if (
            for_openapi
            and isinstance(hint, type)
            and hint in parents
            and is_model(hint)
        ):
            recursive.setdefault(hint, None)
            if hint not in names:
                stem = re.sub(r"[^a-zA-Z0-9._-]", "_", hint.__name__) + "Output"
                name = stem
                suffix = 2
                while name in names.values():
                    name = f"{stem}_{suffix}"
                    suffix += 1
                names[hint] = name
            return "record", {"$ref": f"#/components/schemas/{names[hint]}"}
        if origin is Page and len(args) == 1:
            # The wire representation always includes both keys, even on the last page.
            fields = (("items", list[args[0]]), ("next_cursor", str | None))
        elif (
            isinstance(hint, type)
            and (is_dataclass(hint) or is_model(hint))
            and hint not in parents
        ):
            fields = _public_hints(hint, "result", selected)
        else:
            return None, {}
        properties = {}
        required = []
        for field, child in fields:
            optional = (
                exclude_unset
                and is_model(hint)
                and hasattr(hint, "model_fields")
                and not hint.model_fields[field].is_required()
            )
            field = wire_name(hint, field)
            if not optional:
                required.append(field)
            path = prefix + field
            types[path], properties[field] = visit(
                child, None, (*parents, hint), path + "."
            )
            if not types[path]:
                return None, {}
        record = {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

        if hint in recursive:
            recursive[hint] = record
        return "record", record

    kind, schema = visit(annotation, _selection(annotation, include))
    if recursive:
        schema = {
            **schema,
            "x-hug-definitions": {names[key]: v for key, v in recursive.items()},
        }
    return kind, types if kind else None, schema


def _other_heads(module, selection):
    # An explicit HEAD outside a function selection can still suppress an
    # automatic one. Consult only its path, without planning sibling handlers.
    if not selection:
        return ()
    return (
        entry.name
        for entry in vars(module).get("__hug_bindings__", ())
        if entry.kind == "head"
    )


@planning()
def openapi(path, name, load, select, handler):
    """Export only explicitly registered JSON operations to local stdout."""
    from ._openapi import _document, _plans

    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink):
            target = load(path)
            entries = (entry for _, entry in select(target, "runtime", name))
            settings = vars(target).get("__hug_docs__") or vars(target).get(
                "__hug_openapi__", {}
            )
            document = _document(
                _plans(entries, handler),
                settings.get("title") or path.stem,
                settings.get("version") or "unversioned",
                settings,
                other_heads=_other_heads(target, name),
            )
            encoded = json.dumps(document, sort_keys=True)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - trusted imports can raise with private data
        print(
            f"Cannot export OpenAPI ({type(exc).__name__}). Try hug check --runtime {path.name}",
            file=sys.stderr,
        )
        return 1
    if not document["paths"]:
        print("No registered HTTP operations selected.", file=sys.stderr)
        return 1
    print(encoded)
    return 0


def output_shape(signature, entry, *, for_openapi=False):
    from ._response import body_annotation, command_contract, primary_annotation

    entry = command_contract(signature.return_annotation, entry)
    annotation = body_annotation(primary_annotation(signature.return_annotation, entry))
    if entry.streaming:
        from ._streams import ServerSentEvent, item_type

        # The wire contract describes a single projected item. Switching the
        # producer between sync and async leaves this projection unchanged.
        annotation = item_type(annotation)
        if get_origin(annotation) is ServerSentEvent:
            annotation = get_args(annotation)[0]
        if annotation is bytes:
            return "bytes", {}, {"type": "string", "format": "binary"}
    if entry.kind == "page":
        return None, None, {}
    from ._output_plan import schema

    if (
        not entry.streaming
        and (public := schema(entry.function, annotation, entry, "http")) is not None
    ):
        return public.get("type"), None, public
    return _shape(
        annotation,
        entry.include,
        for_openapi=for_openapi,
        exclude_unset=entry.exclude_unset,
    )


def _inputs(fields, sensitive):
    inputs = []
    for name, kind, choices, default, _, nullable, required in fields:
        kind, options, hint = control(kind, choices)
        limits = choices[0] if hint else None
        choices = options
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
                **(
                    {"items": _inputs(choices, sensitive)}
                    if kind == "records" and not hidden
                    else {}
                ),
                "type": f"optional[{label}]" if nullable else label,
                "required": required,
                "choices": (None if hidden else choices) if choice else [],
                "default": safe_default,
                **({"bounds": json.loads(limits)} if limits and not hidden else {}),
            }
        )
    return inputs


def _describe(fn, entry, handler, sensitive):
    signature = resolved_signature(fn, entry)
    _, _, _, fields = handler(fn, signature, entry.action, entry, None)
    inputs = _inputs(fields, sensitive)
    if entry.kind == "patch":
        from ._registry import UNSET

        for field in inputs:
            param = signature.parameters.get(field["name"])
            if param is not None and param.default is UNSET:
                field["default"] = "UNSET"
    kind, types, _ = output_shape(signature, entry)
    binding = {
        "name": entry.name,
        "function": fn.__name__,
        "line": entry.line,
        "inputs": inputs,
        "output_kind": kind,
        "output": sorted(types) if types is not None else None,
        "providers": len(entry.provide),
        # The registration declares a role, never proof of an access check.
        "actor": "_actor" in entry.provide,
    }
    if rule := result_bounds(
        entry.response_model
        if entry.response_model is not None
        else signature.return_annotation
    ):
        binding["output_bounds"] = json.loads(rule[2][0])
    checks = [names for _, names, _, _ in requirements(fn)]
    checks.extend(getattr(fields, "record_checks", ()))
    if checks:
        binding["preconditions"] = checks
    if rules := guarantees(fn):
        binding["postconditions"] = [["result", *names] for _, names in rules]
    if entry.kind == "cli":
        binding["cli_output"] = entry.cli_output
        if entry.aliases:
            binding["aliases"] = sorted(entry.aliases)
    if entry.streaming:
        from ._streams import has_event_fields

        binding["stream_format"] = entry.stream_format
        if has_event_fields(signature.return_annotation):
            binding["sse_metadata"] = True
        if entry.heartbeat is not None:
            binding["heartbeat"] = entry.heartbeat
    locations = dict(getattr(fields, "locations", entry.inputs))
    for key, location in entry.inputs.items():
        if location[0] in ("embedded", "form"):
            locations[key] = location
    if entry.http and entry.validation_status != 400:
        binding["validation_status"] = entry.validation_status
    if locations:
        binding["locations"] = dict(locations)
    if entry.status != 200 or entry.responses:
        binding["statuses"] = [entry.status, *sorted(entry.responses)]
    if entry.http:
        from .authentication import _security

        declared, required, _ = _security(entry)
        if declared:
            binding["security_schemes"] = sorted(declared)
        if any(required.values()):
            binding["security_scopes"] = required
    if types:
        binding["output_types"] = types
    if entry.timeout_ms is not None:
        binding["timeout_ms"] = entry.timeout_ms
    if entry.http_kind in ("post", "put", "patch"):
        binding["max_body_size"] = entry.max_body_size
    return binding


def _assets(module, path):
    """Describe mount roots relative to the app without reading their contents."""
    mounts = {}
    base = path.resolve().parent
    for prefix, root in vars(module).get("__hug_assets__", ()):
        if (
            type(prefix) is not str
            or not re.fullmatch(r"(?:/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)+", prefix)
            or any(part.endswith(".") for part in prefix.split("/"))
            or prefix in mounts
        ):
            raise ValueError("Invalid asset mount")
        directory = Path(root)
        relative = None
        if directory.is_relative_to(base):
            parts = directory.relative_to(base).parts
            if parts and all(
                not part.startswith(".")
                and not part.endswith((".", " "))
                and all(c.isalnum() or c in "-_. " for c in part)
                for part in parts
            ):
                relative = "/".join(parts)
        mounts[prefix] = relative
    return sorted(mounts.items())


@planning()
def export(path, name, load, select, handler, sensitive):
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink):
            module = load(path)
            entries = select(module, "runtime", name)
            site = prepare_site(module)
            # A function-specific export should reveal no sibling destinations.
            navigation = module.__hug_site__[0] if site is not None and not name else ()
            scope = {"selection": name} if name else {"assets": _assets(module, path)}
            lifespans = len(registered(module))
            plans = (
                (entry, _describe(fn, entry, handler, sensitive))
                for fn, entry in entries
            )
            bindings = [
                {"kind": entry.kind, **description}
                for entry, description in with_automatic_heads(
                    plans, other_heads=_other_heads(module, name)
                )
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
                **scope,
                **({"navigation": navigation} if navigation else {}),
            },
            sort_keys=True,
        )
    )
    return 0
