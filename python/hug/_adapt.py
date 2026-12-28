"""Generate one ordinary local function from the explorer's static description."""

import argparse
import ast
import keyword
import math
import shlex
import sys
from pathlib import Path

from ._explorer import Explorer


def _identifier(name):
    if not name.isascii() or not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError("Choose a public Python name with ASCII identifiers.")
    return name


def _select(target):
    for part in target.split("."):
        if _identifier(part).startswith("_"):
            raise ValueError("Choose a public module and function.")
    root = Path(target.split(".")[0])
    if root.is_dir() or root.with_suffix(".py").exists():
        raise ValueError(f"Local {root} shadows the library. Use an empty directory.")
    explorer = Explorer(target)
    if not explorer.symbol:
        raise ValueError("Select a function, for example math.sqrt.")
    data = explorer.request({"action": "describe", "module": explorer.module})
    if "error" in data:
        raise ValueError(data["error"])
    for form in data["symbols"]:
        if form["name"] == explorer.symbol:
            if form["kind"] not in {"function", "class", "classmethod", "staticmethod"}:
                raise ValueError(
                    f"{target} is listed as {form['kind']}. Choose a function or "
                    "constructor, or write a wrapper to create and manage the object."
                )
            if form.get("requires_own_interface"):
                raise ValueError(form["reason"])
            if not form["signature"]:
                raise ValueError("No static signature. Add a stub or write a wrapper.")
            if not form["parameters"] and not form["signature"].startswith("()"):
                raise ValueError(
                    form["reason"] or "No editable inputs. Write a Python wrapper."
                )
            return explorer.module, form
    raise ValueError(f"No public declaration for {target}. Inspect {explorer.module}.")


def _default(field):
    # A library expression (including a sentinel or mutable object) must
    # remain in the library. Never transplant expressions into executable code.
    try:
        value = ast.literal_eval(field["default"])
    except (ValueError, SyntaxError, TypeError):
        return Ellipsis
    if value is None or type(value) in (str, int, bool):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    return Ellipsis


def _control(field):
    # The wrapper can accept text for collections even when the form has
    # no dedicated editor. Prefer its scalar control for mixed unions.
    if field["kind"] == "VAR_POSITIONAL":
        return "json"
    collections = (
        "Iterable[",
        "Sequence[",
        "Collection[",
        "dict[",
        "list[",
        "Mapping[",
    )
    if field["control"] == "auto" and any(
        option.removeprefix("typing.").startswith(collections)
        for option in (field.get("resolved") or field["annotation"]).split(" | ")
    ):
        return "json"
    return field["control"]


def _input(field, control, default, notes):
    name = field["name"]
    hint = field["annotation"].removeprefix("typing.")
    if control == "choice":
        return "Literal[" + ", ".join(map(repr, field["choices"])) + "]", name
    if control == "json":
        notes.append(f"{name} accepts JSON. Check the decoded shape before use.")
        return "str", f"_json.loads({name})"
    if control == "utf8":
        notes.append(f"{name} is text encoded as UTF-8.")
        return "str", f'{name}.encode("utf-8")'
    scalar = {"integer": "int", "number": "float", "boolean": "bool", "text": "str"}
    kind = scalar.get(control)
    if type(default) in (str, int, float, bool) and not (
        kind == "float" and type(default) is int
    ):
        kind = type(default).__name__
    kind = kind or "str"
    if hint not in (kind, f"{kind} | None", f"Optional[{kind}]"):
        notes.append(f"Review {name} as {kind} against the library signature.")
    return kind, name


def _arguments(form, notes):
    fields = form["parameters"]
    # Explorer can leave out defaulted Python-only controls. Detect gaps
    # before forwarding anything positionally, including *args.
    declaration = ast.parse("def f" + form["signature"] + ": pass").body[0]
    positional = (
        arg.arg for arg in declaration.args.posonlyargs + declaration.args.args
    )
    names = {_identifier(p["name"]) for p in fields}
    if names.intersection({"_json", "_call", "_islice"}):
        raise ValueError("Rename conflicting helper inputs in a manual wrapper.")
    params, args = [], []
    keyword_only = False
    omitted_positional = False
    for field in fields:
        key = field["name"]
        mode = field["kind"]
        if mode in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
            if next(positional, None) != key:
                omitted_positional = True
        elif mode == "VAR_POSITIONAL" and next(positional, None):
            omitted_positional = True
        control = _control(field)
        default = _default(field)
        optional = not field["required"]
        if mode == "VAR_KEYWORD" or (
            optional
            and mode != "VAR_POSITIONAL"
            and (
                default is Ellipsis
                or (mode == "POSITIONAL_ONLY" and omitted_positional)
                or (default is None and control == "auto")
                or (default is not None and control in {"json", "utf8"})
            )
        ):
            notes.append(f"{key} omitted. Leave it to the library.")
            if mode in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
                omitted_positional = True
            continue
        kind, value = _input(field, control, default, notes)
        if mode == "VAR_POSITIONAL":
            if omitted_positional:
                raise ValueError("Write an explicit wrapper for variadic defaults.")
            value = "*" + value
            default = "[]"
        if optional and default is None:
            kind += " | None"
            if value != key:
                value = f"{value} if {key} is not None else None"
        if mode == "KEYWORD_ONLY" and not keyword_only:
            params.append("*")
            keyword_only = True
        params.append(f"{key}: {kind}" + (f" = {default!r}" if optional else ""))
        if mode == "KEYWORD_ONLY" or (
            mode == "POSITIONAL_OR_KEYWORD" and omitted_positional
        ):
            value = f"{key}={value}"
        args.append(value)

    return params, args


def _result(hint, notes, byte_format):
    if hint == "bytes":
        conversion = ".hex()" if byte_format == "hex" else f".decode({byte_format!r})"
        notes.append(f"Bytes become text via {conversion}.")
        return "str", "{}" + conversion
    if hint.removeprefix("datetime.") in {
        "date",
        "datetime",
        "time",
        "Date",
        "DateTime",
    }:
        notes.append("Return the date or time as ISO text.")
        return "str", "{}.isoformat()"
    if hint in {"Decimal", "decimal.Decimal"}:
        notes.append("Return decimal text without rounding to a float.")
        return "str", '"{{}}".format({})'
    if hint.removeprefix("typing.").startswith(("Iterator[", "Generator[")):
        notes.append(
            "Consumes at most 100 items. Check iteration effects and truncation."
        )
        return "", "[item for item in _islice({}, 100)]"
    if hint not in {"int", "float", "str", "bool", "None"}:
        notes.append("Review the result shape and select the fields to return.")
        hint = ""
    return hint, "{}"


def _render(module, form, *, byte_format="hex"):
    symbol = form["name"]
    target = f"{module}.{symbol}"
    owner, _, name = symbol.rpartition(".")
    notes = []
    if form["reason"]:
        notes.append(ascii(form["reason"]))
    if form["overloads"]:
        notes.append("One overload selected. Inspect the alternatives before use.")
    params, args = _arguments(form, notes)
    returns, projection = _result(form["returns"], notes, byte_format)
    header = [
        f"# Adapted from {target}. Review imports, effects and output before running.",
        "#",
        "# Library signature " + ascii(form["signature"]),
        *("# " + note for note in notes),
    ]
    if any(": Literal[" in p for p in params):
        header.extend(["from typing import Literal", "", ""])
    asynchronous = (
        form.get("async", False) or "Requires asynchronous execution" in form["reason"]
    )
    definition = ("async " if asynchronous else "") + f"def {name}"
    parameters = ", ".join(params)
    if len(parameters) > 60:
        parameters = "\n    " + ",\n    ".join(params) + ",\n"
    header.append(
        definition + f"({parameters})" + (f" -> {returns}" if returns else "") + ":"
    )
    summary = form["doc"].strip().split("\n\n", 1)[0] or f"Call {target}."
    header.append("    " + repr(" ".join(summary.splitlines())))
    if any("_json.loads(" in arg for arg in args):
        header.append("    import json as _json")
    if "_islice(" in projection:
        header.append("    from itertools import islice as _islice")
    header.append(f"    from {module} import {owner or name} as _call")
    call = "_call" + (f".{name}" if owner else "")
    values = ", ".join(args)
    if len(values) > 52:
        values = "\n        " + ",\n        ".join(args) + ",\n    "
    body = ("await " if asynchronous else "") + f"{call}({values})"
    if asynchronous and projection != "{}":
        body = f"({body})"
    source = "\n".join(header) + f"\n\n    return {projection.format(body)}\n"
    compile(source, "<wrapper>", "exec")
    return source


def main():
    parser = argparse.ArgumentParser(prog="hug adapt", allow_abbrev=False)
    parser.add_argument("target", metavar="MODULE.FUNCTION")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--output", type=Path, metavar="PATH")
    parser.add_argument("--overload", type=int, metavar="N")
    parser.add_argument("--bytes", choices=["hex", "ascii", "utf-8"], default="hex")
    args = parser.parse_args()
    try:
        module, form = _select(args.target)
        if args.overload is not None:
            variants = form.get("variants", ())
            if not 1 <= args.overload <= len(variants):
                raise ValueError(
                    "Choose an overload listed by hug inspect, starting at 1."
                )
            form = {**form, **variants[args.overload - 1]}
            if form["reason"]:
                raise ValueError(form["reason"])
        source = _render(module, form, byte_format=args.bytes)
        path = args.output or Path(args.target.replace(".", "_") + ".py")
        if path.suffix != ".py" or path.stem == module.split(".")[0]:
            raise ValueError("Choose a new .py file that does not shadow the library.")
        root = module.split(".")[0]
        if (path.parent / f"{root}.py").exists() or (path.parent / root).is_dir():
            raise ValueError(
                f"Local {root} shadows the library in the output directory."
            )
        if args.preview:
            sys.stdout.write(source)
            return
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(source)
        print(f"Created {path}. Review the source before running.")
        selected = f"{path}:{form['name'].split('.')[-1]}"
        print(f"Inspect with hug inspect {shlex.quote(selected)}")
    except FileExistsError:
        parser.error("Destination already exists. Choose another --output PATH.")
    except (ValueError, OSError, RecursionError, SyntaxError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
