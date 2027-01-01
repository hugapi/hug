"""An explicit grant for one reviewed library form on a local transport."""

import argparse
import ast
import inspect
import json
import sys
from pathlib import Path
from typing import Literal

from hug._errors import InputError

from . import _native, _worker
from ._async import AsyncBridge
from ._explorer import _hint
from ._library import _MISMATCH
from ._library_cli import describe
from ._signatures import _hide_default


def _shapes(node, variables):
    # Look only at the outer collection. A union in the item annotation
    # does not make the parameter itself a union.
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _shapes(node.left, variables) | _shapes(node.right, variables)
    head = node.value if isinstance(node, ast.Subscript) else node
    name = head.id if isinstance(head, ast.Name) else getattr(head, "attr", None)
    if name in {"dict", "Dict", "Mapping", "MutableMapping"}:
        return {dict}
    if name in {"Iterable", "Sequence", "Collection"}:
        # Strings are iterable too. An unconstrained element type can
        # accept either representation. Preserve numeric array schemas.
        item = node.slice if isinstance(node, ast.Subscript) else None
        if (
            item is None
            or isinstance(item, ast.Name)
            and item.id in {"str", "Any", "object", *variables}
        ):
            return {list | str}
        return {list}
    if name in {"list", "List", "tuple", "Tuple", "set", "Set"}:
        return {list}
    return {object}


def _operand(field):
    if "typed_dict" in field:
        return dict
    if field["kind"] == "VAR_POSITIONAL":
        return list
    if field["kind"] == "VAR_KEYWORD":
        return dict
    if field["control"] not in {"auto", "json"}:
        return None
    try:
        shapes = _shapes(
            ast.parse(_hint(field), mode="eval").body, field.get("type_variables", ())
        )
    except (SyntaxError, ValueError, RecursionError):
        return object
    if object in shapes:
        return object
    return list | dict if len(shapes) > 1 else shapes.pop()


_OPERANDS = {
    list: "library_array",
    list | str: "library_sequence",
    dict: "library_object",
    list | dict: "library_collection",
    object: "library_value",
}
_OPERANDS.update({shape | None: tag for shape, tag in _OPERANDS.items()})


def _parameter(field):
    name = field["name"]
    if not name.isidentifier() or name.startswith("_") or _hide_default(name):
        raise ValueError("For private inputs or a receiver, write a reviewed wrapper.")
    kind = field["control"]
    annotation = _operand(field) or {
        "integer": int,
        "number": float,
        "boolean": bool,
    }.get(kind, str)
    if kind == "choice":
        annotation = Literal[tuple(field["choices"])]
    # Omitted library defaults stay in Python, including non-literal defaults.
    default = inspect.Parameter.empty
    if not field["required"]:
        default = None
        annotation = annotation | None
    return inspect.Parameter(
        name, inspect.Parameter.KEYWORD_ONLY, annotation=annotation, default=default
    )


def select(target, *, trusted, overload=None):
    root = Path(target.partition(".")[0])
    if root.is_dir() or root.with_suffix(".py").exists():
        raise ValueError(
            "A local module shadows this library. Choose a local file explicitly or change directories."
        )
    explorer, form = describe(target)
    selection = {}
    if overload is not None:
        variants = form.get("variants", ())
        if not 1 <= overload <= len(variants):
            raise ValueError(
                "Choose a listed overload from hug inspect, starting at 1."
            )
        # Pin schema and execution together. A caller cannot select a different
        # signature by supplying a tool input or request metadata.
        selection["variant"] = overload - 1
        form = {**form, **variants[overload - 1]}
    if form["reason"] or form["kind"] not in {
        "function",
        "class",
        "staticmethod",
        "classmethod",
        "method",
    }:
        raise ValueError(
            form["reason"] or "Select one callable or use a reviewed wrapper."
        )
    if explorer.external and not trusted:
        raise ValueError(
            "Review the installed package and add --trust-library. Each request can execute code with your account permissions."
        )
    names = {}
    parameters = []
    for field in form["parameters"]:
        original = field["name"]
        if original.startswith("new."):
            key = original[4:]
            if key.startswith("_") or _hide_default(key):
                raise ValueError(
                    "Use a reviewed wrapper for private constructor inputs."
                )
            field = dict(field, name="new_" + key)
        parameter = _parameter(field)
        if parameter.name in names:
            raise ValueError(
                "Constructor and method inputs overlap. Rename inputs in a wrapper."
            )
        names[parameter.name] = original
        parameters.append(parameter)
    signature = inspect.Signature(parameters)

    variadics = {
        field["name"]
        for field in form["parameters"]
        if field["kind"].startswith("VAR_")
    }

    def call(**arguments):
        values = {
            names[key]: value
            if value is None or isinstance(value, str)
            else json.dumps(value, allow_nan=False)
            for key, value in arguments.items()
            # Null variadic containers mean no extra positional or keyword inputs.
            if value is not None or names[key] not in variadics
        }
        if sum(len(v) for v in values.values() if v is not None) > 65536:
            raise InputError(
                max(values, key=lambda key: len(values[key] or "")),
                "Use at most 65536 characters across all inputs.",
            )
        reply = explorer.request(
            {
                "action": "run",
                "module": explorer.module,
                "symbol": explorer.symbol,
                "values": values,
                "trust": trusted,
                **selection,
            }
        )
        if reply.get("error") == _MISMATCH:
            raise _native._LibraryChanged
        if "input_field" in reply:
            key = next(
                k for k, original in names.items() if original == reply["input_field"]
            )
            raise InputError(key, reply["error"])
        if "error" in reply:
            raise ValueError(
                "The library call failed. Check inputs and review the selected origin."
            )
        if reply["truncated"]:
            raise _native._IncompleteLibraryResult
        return reply["result"]

    call.__name__ = explorer.symbol.rsplit(".", 1)[-1]
    call.__doc__ = f"Call {target}."
    if form["kind"] == "method":
        call.__doc__ += " Each call constructs a new receiver using the new_ inputs."
    if form.get("receiver_result"):
        call.__doc__ += (
            " Returns return_value and the updated receiver. Changes are not saved."
        )
    call.__doc__ += (
        " An opaque or oversized result can fail after the call has run."
        " Do not retry an incomplete result. Use a reviewed Python wrapper"
        " that returns only selected public values."
    )
    return call, signature, form


def plan(selection, bridge):
    from ._typed_dict import schema

    call, signature, form = selection
    records = {
        field["name"].replace("new.", "new_", 1): schema(field["typed_dict"])
        for field in form["parameters"]
        if "typed_dict" in field
    }
    # The explorer consumes text. Keep the worker's normal field checks,
    # then mark only library operands for native JSON binding.
    operands = {}
    parameters = []
    for parameter in signature.parameters.values():
        if tag := _OPERANDS.get(parameter.annotation):
            operands[parameter.name] = tag
            parameter = parameter.replace(
                annotation=str | None if parameter.default is None else str
            )
        parameters.append(parameter)
    with _worker.planning():
        handler, name, doc, fields = _worker._handler(
            call, signature.replace(parameters=parameters), "serve", None, bridge
        )
    return (
        handler,
        name,
        doc,
        [
            (key, "library_typed_dict", json.dumps(records[key]), *rest)
            if key in records
            else (key, operands.get(key, kind), choices, *rest)
            for key, kind, choices, *rest in fields
        ],
    )


def main():
    parser = argparse.ArgumentParser(prog="hug", allow_abbrev=False)
    parser.add_argument("transport", choices=["serve", "mcp"])
    parser.add_argument("target")
    parser.add_argument("--expose-library", action="store_true")
    parser.add_argument("--trust-library", action="store_true")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--overload", type=int, metavar="N")
    args = parser.parse_args()
    if not args.expose_library and not args.preview:
        parser.error(
            "Review the target with --preview, then grant --expose-library for this function only."
        )
    try:
        selection = select(
            args.target,
            trusted=args.trust_library or args.preview,
            overload=args.overload,
        )
        call, signature, form = selection
        if args.preview:
            print(f"{call.__name__}{signature}\n{form['origin']}\n{call.__doc__}")
            print(
                "This selection allows repeated local calls. Imports and calls can execute code. Use --expose-library"
                + (" and --trust-library." if form["external"] else ".")
            )
            return 0
        if args.transport == "mcp":
            from ._mcp import _serve

            _serve(None, [], library=selection)
            return 0
        with AsyncBridge() as bridge:
            return _native.execute(
                "serve", plan(selection, bridge), [], False, None, []
            )
    except (ValueError, TypeError, OSError, _native.PlanError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
