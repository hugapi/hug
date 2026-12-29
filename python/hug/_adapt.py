"""Generate one ordinary local function from the explorer's static description."""

import argparse
import ast
import inspect
import keyword
import math
import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import _stdlib_inputs
from ._adapt_guide import _TABLE_GUIDANCE, review
from ._explorer import Explorer
from ._explorer_call import _hidden
from ._signatures import _hide_default


_ARRAY_AND_COLUMNS = (
    "--result array for tolist() or --result columns for to_dict(orient='list')."
)


def _identifier(name):
    if not name.isascii() or not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError("Choose a public Python name with ASCII identifiers.")
    return name


def _receiver(form, symbols):
    owner = form["name"].partition(".")[0]
    constructor = next((s for s in symbols if s["name"] == owner), None)
    if not constructor or constructor.get("requires_own_interface"):
        raise ValueError("Review the constructor in its own interface.")
    # Explorer may use a different constructor overload for methods (e.g.
    # list.count needs an iterable). Match its exact fields before forwarding.
    inputs = [
        dict(p, name=p["name"][4:])
        for p in form["parameters"]
        if p["name"].startswith("new.")
    ]
    for candidate in (constructor, *constructor.get("variants", ())):
        if (
            candidate["parameters"] == inputs
            and not candidate["reason"]
            and candidate["signature"]
        ):
            return dict(candidate, name=owner)
    raise ValueError("No matching constructor signature. Write a Python wrapper.")


def _conditional_review(symbol, suffix):
    """Suggest separate public selections. Never select a branch on the user's behalf."""
    commands = []
    for path in symbol["conditional_candidates"]:
        target = path + suffix
        try:
            catalog = Explorer(target).catalog()
        except (ValueError, OSError):
            continue
        if catalog["module"] != path.rpartition(".")[0]:
            continue
        (entry,) = catalog["symbols"]
        if (
            entry["kind"] not in ({"method"} if suffix else {"class", "function"})
            or entry["source"] != "source"
            or "defined_in" in entry
            or entry["reason"]
            or not entry["signature"]
        ):
            continue
        option = " --construct" if suffix else ""
        commands.append(f"hug adapt {target}{option} --preview")
    reason = symbol["reason"]
    if commands:
        reason += " Preview a separate implementation. Behavior may differ.\n"
        reason += "\n".join(commands)
    return reason


def _select(target, *, construct=False):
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
            if "conditional_candidates" in form:
                raise ValueError(_conditional_review(form, ""))
            if form["kind"] in {"method", "property"}:
                if form["reason"]:
                    if form["kind"] == "property" and explorer.external:
                        owner, _, field = target.rpartition(".")
                        constructor = next(
                            (
                                item
                                for item in data["symbols"]
                                if item["name"] == owner.rsplit(".", 1)[-1]
                            ),
                            None,
                        )
                        if (
                            constructor
                            and not constructor["reason"]
                            and not constructor.get("requires_own_interface")
                            and not _hidden(field)
                            and not _hide_default(field)
                        ):
                            raise ValueError(
                                f"{form['reason']} Reading a property can run code. "
                                f"Review with hug adapt {owner} --field {field} --preview."
                            )
                    raise ValueError(form["reason"])
                if not construct:
                    raise ValueError("Review construction with --construct --preview.")
                form = dict(form, receiver=_receiver(form, data["symbols"]))
            elif construct:
                raise ValueError(
                    "--construct requires an eligible instance method or property."
                )
            elif form["kind"] not in {
                "function",
                "class",
                "classmethod",
                "staticmethod",
            }:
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
            return explorer.module, dict(form, origin=data["origin"])
    owner, dot, member = explorer.symbol.partition(".")
    if dot and "." not in member:
        for form in data["symbols"]:
            if form["name"] == owner and "conditional_candidates" in form:
                raise ValueError(_conditional_review(form, dot + member))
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


def _control(field, default):
    # The wrapper can accept text for collections even when the form has
    # no dedicated editor. Prefer its scalar control for mixed unions.
    if field["kind"] == "VAR_POSITIONAL":
        return "json"
    if type(default) in (str, int, float, bool) and field["control"] in {
        "auto",
        "json",
        "utf8",
    }:
        return "auto"
    if (
        field["required"]
        and field["control"] == "auto"
        and "str" in (field.get("resolved") or field["annotation"]).split(" | ")
    ):
        return "text"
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


def _input(field, control, default, notes, tips):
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
        alternatives = (field.get("resolved") or hint).split(" | ")
        if (
            kind == "str"
            and (field["required"] or default is None)
            and (
                control == "auto" or {"int", "bool", "float"}.intersection(alternatives)
            )
        ):
            tips.append(
                f"{name} stays text. If you need JSON values like 3 or [1,2], "
                f"add --json-input {name}."
            )
        else:
            notes.append(f"Review {name} as {kind} against the library signature.")
    return kind, name


def _include_converter(rule, helpers):
    # Only copy self-contained functions from Hug's own source. Never read
    # executable expressions or converter names from a target or its stubs.
    dependencies = {
        _stdlib_inputs._decimal: (),
        _stdlib_inputs._context: (),
        _stdlib_inputs._fraction: (_stdlib_inputs._from_decimal,),
        _stdlib_inputs._from_decimal: (_stdlib_inputs._decimal,),
        _stdlib_inputs._offset: (),
        _stdlib_inputs._zone: (_stdlib_inputs._offset,),
        _stdlib_inputs._date: (),
        _stdlib_inputs._time: (),
        _stdlib_inputs._when: (),
        _stdlib_inputs._normal: (),
    }
    if rule not in dependencies:
        raise ValueError("Write a Python wrapper for this input conversion.")
    for dependency in dependencies[rule]:
        _include_converter(dependency, helpers)
    if rule not in helpers:
        try:
            helpers[rule] = inspect.getsource(rule).rstrip()
        except (OSError, TypeError) as error:
            raise ValueError(
                "Input conversion source unavailable. Write a Python wrapper."
            ) from error


def _arguments(module, form, notes, helpers, json_inputs, tips, *, prefix=""):
    fields = form["parameters"]
    # Explorer can leave out defaulted Python-only controls. Detect gaps
    # before forwarding anything positionally, including *args.
    declaration = ast.parse("def f" + form["signature"] + ": pass").body[0]
    positional = (
        arg.arg for arg in declaration.args.posonlyargs + declaration.args.args
    )
    params, args = [], []
    keyword_only = False
    omitted_positional = False
    for field in fields:
        key = _identifier(field["name"])
        name = prefix + key
        if key.startswith("_") and field["required"]:
            raise ValueError("Private inputs require a manual wrapper.")
        mode = field["kind"]
        if mode in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
            if next(positional, None) != key:
                omitted_positional = True
        elif mode == "VAR_POSITIONAL" and next(positional, None):
            omitted_positional = True
        default = _default(field)
        control = _control(field, default)
        optional = not field["required"]
        decode = name in json_inputs
        if decode:
            if (
                key.startswith("_")
                or mode == "VAR_KEYWORD"
                or field["control"] in {"choice", "utf8"}
                or _stdlib_inputs._rule(module, form["name"], key)
                or (optional and mode != "VAR_POSITIONAL" and default is not None)
            ):
                raise ValueError(
                    f"Cannot replace conversion or default for {name}. Edit a reviewed wrapper."
                )
            control = "json"
        if (
            key.startswith("_")
            or mode == "VAR_KEYWORD"
            or (
                optional
                and mode != "VAR_POSITIONAL"
                and (
                    default is Ellipsis
                    or (mode == "POSITIONAL_ONLY" and omitted_positional)
                    or (default is None and control == "auto")
                    or (default is not None and control in {"json", "utf8"})
                )
            )
        ):
            notes.append(f"{name} omitted. Leave it to the library.")
            if mode in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
                omitted_positional = True
            continue
        if decode:
            json_inputs.remove(name)
        rule = _stdlib_inputs._rule(module, form["name"], key)
        preserve_sentinel = False
        if rule:
            _include_converter(rule, helpers)
            # Fraction's default numerator is 0, but the converter takes text.
            if optional and default is not None:
                default = str(default)
            raw = name
            if control == "json":
                notes.append(
                    f"{name} accepts JSON. See {rule.__name__} for required fields."
                )
                raw = f"_json.loads({name})"
            kind, value = "str", f"{rule.__name__}({raw})"
        elif (
            control == "text"
            and type(default) in (float, int)
            and "str" in field["annotation"].split(" | ")
            and optional
        ):
            # A numeric sentinel must not turn a text field into an integer.
            notes.append(f"{name} accepts text. Omit it to pass {default!r}.")
            kind, value = "str", f"{name} if {name} is not None else {default!r}"
            default = None
            preserve_sentinel = True
        else:
            kind, value = _input(dict(field, name=name), control, default, notes, tips)
        if mode == "VAR_POSITIONAL":
            if omitted_positional:
                raise ValueError(
                    f"Extra positional arguments would fill an omitted input before *{key}. "
                    "Review --required-only --preview to skip optional inputs, "
                    "or write an explicit wrapper."
                )
            value = "*" + value
            default = "[]"
        if optional and default is None:
            kind += " | None"
            if value != name and not preserve_sentinel:
                value = f"{value} if {name} is not None else None"
        if mode == "KEYWORD_ONLY" and not keyword_only:
            params.append("*")
            keyword_only = True
        params.append(f"{name}: {kind}" + (f" = {default!r}" if optional else ""))
        if mode == "KEYWORD_ONLY" or (
            mode == "POSITIONAL_OR_KEYWORD" and omitted_positional
        ):
            value = f"{key}={value}"
        args.append(value)

    return params, args


def _result(hint, notes, byte_format, result, field):
    if field is not None:
        if _hidden(_identifier(field)) or _hide_default(field):
            raise ValueError("Choose a public, non-sensitive field.")
        notes.append(
            f"Reading .{field} may run a descriptor or other lookup code. Review its effects and data."
        )
        return "", "{}." + field
    if result == "raw":
        notes.append(
            "Keep the original result. Choose a data projection before exposing it."
        )
        return "", "{}"
    if result == "text":
        notes.append(
            "str() can run custom __str__ code and expose private data. Review the full output."
        )
        return "str", "_text({})"
    if result == "array":
        notes.append(
            "Call tolist() on the result. Review array size and element types."
        )
        return "", "{}.tolist()"
    if result == "image":
        notes.append(
            "Return mode, size and the top-left pixel. Reading pixels can load image data."
        )
        return (
            "",
            "({0}.mode, {0}.size, {0}.getpixel((0, 0)) if {0}.width and {0}.height else None)",
        )
    if result == "records":
        notes.append(
            "Export all rows as records. Review size, column names and sensitive data."
        )
        return "", '{}.to_dict(orient="records")'
    if result == "columns":
        notes.append(
            "Call to_dict(orient='list'). Review the columns and data before sharing."
        )
        return "", '{}.to_dict(orient="list")'
    if result == "items":
        notes.append(
            "Consume at most 100 items. Review iteration effects and truncation."
        )
        return "", "[item for item in _islice({}, 100)]"
    if hint == "bytes" or byte_format is not None:
        byte_format = byte_format or "hex"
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
        hint = ""
    return hint, "{}"


def _values(args):
    values = ", ".join(args)
    if len(values) > 52:
        return "\n        " + ",\n        ".join(args) + ",\n    "
    return values


def _render(
    module,
    form,
    *,
    byte_format=None,
    result=None,
    field=None,
    json_inputs=(),
    required_only=False,
    tips=None,
    function_name=None,
):
    if not (
        result
        or field
        or byte_format
        or json_inputs
        or required_only
        or form.get("receiver_result")
    ):
        from ._adapt_defaults import defaults

        proposed = defaults(module, form)
        if proposed:
            source = _render(
                module, form, tips=tips, function_name=function_name, **proposed
            )
            note = "Proposed type conversion. Review before use or choose --result raw to keep the original value."
            if tips is not None:
                tips.append(note)
            return "# " + note + "\n" + source
    if len(json_inputs) != len(set(json_inputs)):
        raise ValueError("Specify each JSON input once.")
    json_inputs = set(json_inputs)
    symbol = form["name"]
    target = f"{module}.{symbol}"
    owner, _, name = symbol.rpartition(".")
    notes = []
    if tips is None:
        tips = []
    if form["reason"]:
        notes.append(ascii(form["reason"]))
    if form["overloads"]:
        notes.append("One overload selected. Inspect the alternatives before use.")
    if required_only:
        notes.append(
            "Only required fields are forwarded. The installed library supplies its own defaults."
        )

        def required(signature):
            return dict(
                signature,
                parameters=[p for p in signature["parameters"] if p["required"]],
            )

        form = required(form)
        if form.get("receiver"):
            form["receiver"] = required(form["receiver"])
    helpers = {}
    init = []
    receiver = form.get("receiver")
    if receiver:
        notes.append("Constructor signature " + ascii(receiver["signature"]))
        notes.append(
            "Construct a fresh object on every call. Review initialization and cleanup."
        )
        if form["kind"] == "property":
            notes.append("Reading this property runs descriptor code.")
        fields = [p for p in form["parameters"] if not p["name"].startswith("new.")]
        prefix = "new_"
        method_names = {p["name"] for p in fields}
        while any(prefix + p["name"] in method_names for p in receiver["parameters"]):
            prefix += "new_"
        params, init = _arguments(
            module, receiver, notes, helpers, json_inputs, tips, prefix=prefix
        )
        inputs, args = _arguments(
            module, dict(form, parameters=fields), notes, helpers, json_inputs, tips
        )
        if params and inputs:
            if "*" not in params:
                params.append("*")
            inputs = [p for p in inputs if p != "*"]
        params.extend(inputs)
    else:
        params, args = _arguments(module, form, notes, helpers, json_inputs, tips)
    if json_inputs:
        raise ValueError(
            "Choose a generated parameter for --json-input. Review the signature with --preview."
        )
    if form["overloads"] and any(" = " in param for param in params):
        tips.append("Use --required-only to leave optional defaults to the library.")
    change = form.get("receiver_result")
    if change:
        if result or field or byte_format:
            raise ValueError(
                "This method changes its receiver. Edit the wrapper to project the updated collection."
            )
        notes.append(
            "Return both the method result and the collection after the change."
        )
        returns, projection = "", "{}"
    else:
        returns, projection = _result(
            form["returns"], notes, byte_format, result, field
        )
        different_returns = any(
            variant["returns"] != form["returns"]
            for variant in form.get("variants", ())
        )
        if projection == "{}" and (not returns or different_returns):
            if different_returns:
                tips.append(
                    "Return types vary. Check hug inspect and select with --overload N."
                )
            tips.extend(
                [
                    "The result passes through unchanged. For non-plain data, choose one option.",
                    "--result text for str() or --field PUBLIC_NAME for one public attribute.",
                    _ARRAY_AND_COLUMNS,
                    "--result items for the first 100 iterable items or --bytes hex for bytes.",
                    "Check the result type first. Conversions may run code or expose private data.",
                ]
            )
    header = [
        f"# Adapted from {target}. Review imports, effects and output before running.",
        "#",
        "# Library signature " + ascii(form["signature"]),
        *("# " + note for note in notes + tips),
    ]
    if any(": Literal[" in p for p in params):
        header.extend(["from typing import Literal", "", ""])
    for source in helpers.values():
        header.extend(["", "", source])
    if helpers:
        header.extend(["", ""])
    asynchronous = (
        form.get("async", False) or "Requires asynchronous execution" in form["reason"]
    )
    wrapper = _identifier(function_name or name)
    if wrapper.startswith("_"):
        raise ValueError("Choose a public function name.")
    definition = ("async " if asynchronous else "") + f"def {wrapper}"
    parameters = ", ".join(params)
    if len(parameters) > 60:
        parameters = "\n    " + ",\n    ".join(params) + ",\n"
    header.append(
        definition + f"({parameters})" + (f" -> {returns}" if returns else "") + ":"
    )
    summary = form["doc"].strip().split("\n\n", 1)[0] or f"Call {target}."
    header.append("    " + repr(" ".join(summary.splitlines())))
    if change:
        convert = "dict" if change == "mapping" else "list"
        header.append(f"    from builtins import {convert} as _snapshot")
    if result == "text":
        header.append("    from builtins import str as _text")
    if any("_json.loads(" in arg for arg in init + args):
        header.append("    import json as _json")
    if "_islice(" in projection:
        header.append("    from itertools import islice as _islice")
    header.append(f"    from {module} import {owner or name} as _call")
    header.append("")
    if receiver:
        header.append(f"    _receiver = _call({_values(init)})")
        call = f"_receiver.{name}"
    else:
        call = "_call" + (f".{name}" if owner else "")
    body = call if form["kind"] == "property" else f"{call}({_values(args)})"
    if asynchronous:
        body = "await " + body
    if change:
        header.append(f"    _result = {body}")
        body = '{"return_value": _result, "receiver": _snapshot(_receiver)}'
    elif result or field:
        header.append(f"    _result = {body}")
        body = "_result"
    elif asynchronous and projection != "{}":
        body = f"({body})"
    header.append(f"    return {projection.format(body)}")
    source = "\n".join(header) + "\n"
    compile(source, "<wrapper>", "exec")
    return source


def main():
    parser = argparse.ArgumentParser(prog="hug adapt", allow_abbrev=False)
    parser.add_argument("target", metavar="MODULE.FUNCTION")
    parser.add_argument(
        "--guide",
        action="store_true",
        help="review input and result conversions interactively",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true")
    mode.add_argument(
        "--design", action="store_true", help="save and open the wrapper in Studio"
    )
    parser.add_argument("--output", type=Path, metavar="PATH")
    parser.add_argument(
        "--required-only",
        action="store_true",
        help="leave all optional values to the library",
    )
    parser.add_argument("--overload", type=int, metavar="N")
    parser.add_argument(
        "--construct",
        action="store_true",
        help="create a fresh receiver for a method or property",
    )
    parser.add_argument(
        "--json-input",
        action="append",
        default=[],
        metavar="NAME",
        help="decode JSON for this wrapper input, repeatable",
    )
    conversions = parser.add_mutually_exclusive_group()
    conversions.add_argument(
        "--result",
        choices=["text", "array", "columns", "records", "image", "items", "raw"],
        help="explicit result conversion. " + _TABLE_GUIDANCE,
    )
    conversions.add_argument(
        "--field", metavar="PUBLIC_NAME", help="read one public result attribute"
    )
    conversions.add_argument("--bytes", choices=["hex", "ascii", "utf-8"])
    args = parser.parse_args()
    try:
        module, form = _select(args.target, construct=args.construct)
        if args.overload is not None:
            variants = form.get("variants", ())
            if not 1 <= args.overload <= len(variants):
                raise ValueError(
                    "Choose an overload listed by hug inspect, starting at 1."
                )
            form = {**form, **variants[args.overload - 1]}
            if form["reason"]:
                raise ValueError(form["reason"])
        path = args.output or Path(args.target.replace(".", "_") + ".py")
        if path.suffix != ".py" or path.stem == module.split(".")[0]:
            raise ValueError("Choose a new .py file that does not shadow the library.")
        root = module.split(".")[0]
        if (path.parent / f"{root}.py").exists() or (path.parent / root).is_dir():
            raise ValueError(
                f"Local {root} shadows the library in the output directory."
            )
        tips = []
        if args.guide:
            if (
                args.preview
                or args.required_only
                or args.json_input
                or any(
                    value is not None for value in (args.result, args.field, args.bytes)
                )
            ):
                raise ValueError(
                    "Use --guide on its own to choose conversions and review the source."
                )
            args.output = path
            source = review(
                args, form, lambda **options: _render(module, form, **options)
            )
            if source is None:
                return
        else:
            source = _render(
                module,
                form,
                byte_format=args.bytes,
                result=args.result,
                field=args.field,
                json_inputs=args.json_input,
                required_only=args.required_only,
                tips=tips,
            )
        # Keep the preview identical to the reviewed file. Advice goes to
        # the terminal even when stdout is redirected to a Python file.
        if args.result in ("records", "columns") or _ARRAY_AND_COLUMNS in tips:
            print(_TABLE_GUIDANCE, file=sys.stderr)
        if args.preview:
            sys.stdout.write(source)
            return
        if args.design:
            absolute = path.absolute()
            if (
                ".." in path.parts
                or not absolute.is_relative_to(Path.cwd())
                or absolute.parent.resolve() != absolute.parent
                or ":" in str(absolute.relative_to(Path.cwd()))
                or str(path).startswith("-")
            ):
                raise ValueError(
                    "Choose a local Studio output such as --output tool.py."
                )
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(source)
        print(f"Created {path}. Review the source before running.")
        if tips:
            print(
                f"Review options for {args.target} with --preview before saving again."
            )
            for tip in tips:
                print(f"  {tip}")
        selected = f"{path}:{form['name'].split('.')[-1]}"
        print(f"Inspect with hug inspect {shlex.quote(selected)}")
    except FileExistsError:
        parser.error("Destination already exists. Choose another --output PATH.")
    except (ValueError, OSError, RecursionError, SyntaxError) as error:
        parser.error(str(error))

    if args.design:
        print(f"Module origin {form['origin']!a}")
        signature = ascii(form["signature"])[1:-1]
        print(f"Declaration ({form['source']}) {args.target}{signature}")
        command = f"hug design {shlex.quote(selected)}"
        print(f"Opening Studio with {command}", flush=True)
        cli = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
        try:
            status = subprocess.run(
                [cli, "design", selected],
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                check=False,
            ).returncode
        except OSError as error:
            parser.error(f"Wrapper saved. Cannot start hug design. {error}")
        if status:
            parser.exit(
                status if status > 0 else 1, f"Wrapper saved. Retry with {command}\n"
            )


if __name__ == "__main__":
    main()
