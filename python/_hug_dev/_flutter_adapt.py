"""Review a single generated wrapper in the private library explorer."""

import ast
import json
import os
import secrets
import stat
import sys
from pathlib import Path

from hug._examples import example

from . import _adapt
from ._example_runs import _literal
from ._example_suite import _SCALARS
from ._fixtures import _json
from ._signatures import _hide_default


def _filename(name, module):
    if type(name) is not str:
        raise ValueError("Choose a Python filename.")
    stem = name.removesuffix(".py")
    if (
        not stem.isascii()
        or not stem.isidentifier()
        or stem.startswith("_")
        or stem in sys.stdlib_module_names
        or stem
        in {
            "hug",
            "hug_flutter",
            "sitecustomize",
            "usercustomize",
            module.split(".")[0],
        }
        or len(stem) > 120
    ):
        raise ValueError(
            "Choose a new public module name like my_app.py, without a path or library name."
        )
    return _adapt._identifier(stem) + ".py"


def _decode(text, label):
    # Chromium rounds integers outside the exact range of a JavaScript number.
    # Parse the original field text here, before the usual public-literal checks.
    if type(text) is str:
        try:
            return _json(text)
        except json.JSONDecodeError:
            pass
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from None
    raise ValueError(f"Enter valid JSON for {label}.")


def _parameters(form, omitted, defaults):
    # Keep the original signature for _arguments' positional gap checks.
    fields = []
    remaining = set(omitted) | set(defaults)
    for field in form["parameters"]:
        key = field["name"]
        if key in remaining:
            if key.startswith(("new.", "_")) or field["kind"].startswith("VAR_"):
                raise ValueError("Edit constructor and variadic inputs in Python.")
            remaining.remove(key)
            if key in omitted:
                if field["required"] or key in defaults:
                    raise ValueError(
                        f"Keep {key} exposed or remove its custom default."
                    )
                continue
            value = defaults[key]
            if type(value) is dict and set(value) == {"json"}:
                value = _decode(value["json"], f"Default for {key}")
            original = _adapt._default(field)
            kind = {"integer": int, "number": float, "boolean": bool, "text": str}.get(
                field["control"]
            )
            # The fallback can differ from the argument supplied at call time.
            # For example, a text input may forward a numeric sentinel on omission.
            labels = {int: "integer", float: "number", bool: "boolean", str: "string"}
            reason = ""
            if type(original) in labels:
                kind = type(original)
                reason = " to match the library default"
            if _hide_default(key) or kind is None:
                raise ValueError(f"Cannot set a public scalar default for {key}.")
            if type(value) is not kind and not (kind is float and type(value) is int):
                raise ValueError(
                    f"Default for {key} must be a public JSON {labels[kind]}{reason}. "
                    "Leave it blank to keep the signature."
                )
            _literal(value)
            field = dict(field, required=False, default=repr(value))
        fields.append(field)
    if remaining:
        raise ValueError("Choose listed parameters only.")
    return dict(form, parameters=fields)


def _matches_input(annotation, value):
    # Read the generated annotation, not the library's pre-conversion type.
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        return _matches_input(annotation.left, value) or _matches_input(
            annotation.right, value
        )
    if isinstance(annotation, ast.Constant):
        return annotation.value is None and value is None
    if isinstance(annotation, ast.Name):
        return type(value) in _SCALARS.get(annotation.id, ())
    if (
        isinstance(annotation, ast.Subscript)
        and ast.unparse(annotation.value) == "Literal"
    ):
        choices = annotation.slice
        options = choices.elts if isinstance(choices, ast.Tuple) else [choices]
        return type(value) is str and any(
            isinstance(item, ast.Constant) and item.value == value for item in options
        )
    return False


def _with_example(source, inputs, expected):
    # Use the same public-literal restrictions as a handwritten example.
    _literal(expected)
    example(**inputs).returns(expected)
    function = ast.parse(source).body[-1]
    args = function.args
    names = {p.arg for p in args.args + args.kwonlyargs}
    required = {p.arg for p in args.args[: len(args.args) - len(args.defaults)]}
    required.update(
        p.arg
        for p, default in zip(args.kwonlyargs, args.kw_defaults)
        if default is None
    )
    if not required <= inputs.keys() <= names or any(_hide_default(k) for k in names):
        raise ValueError(
            "Use the generated Python input names and include every required input."
        )
    for param in args.args + args.kwonlyargs:
        if param.arg in inputs and not _matches_input(
            param.annotation, inputs[param.arg]
        ):
            raise ValueError(
                f"Example inputs: match {param.arg} to {ast.unparse(param.annotation)} "
                "in the generated function."
            )
    arguments = ", ".join(f"{key}={value!r}" for key, value in inputs.items())
    lines = source.splitlines(keepends=True)
    lines.insert(
        function.lineno - 1,
        f"import hug\n\n\n@hug.example({arguments}).returns({expected!r})\n",
    )
    return "".join(lines)


def _preview(current, message):
    if not current or message.get("module") != current[0]:
        raise ValueError("Select the module again before adapting it.")
    symbol = message["symbol"]
    selected = current[1].get(symbol)
    if not selected:
        raise ValueError("Select a listed callable.")
    target = f"{current[0]}.{symbol}"
    module, form = _adapt._select(
        target, construct=selected["kind"] in {"method", "property"}
    )
    if module != current[0] or form["origin"] != current[2]["origin"]:
        raise ValueError("Module origin changed. Reopen the explorer.")
    if "variant" in message:
        index = message["variant"]
        variants = form.get("variants", [])
        if type(index) is not int or not 0 <= index < len(variants):
            raise ValueError("Choose a listed overload.")
        form = {**form, **variants[index]}
        if form["reason"]:
            raise ValueError(form["reason"])
    conversion = message.get("conversion", "")
    options = {
        "": {},
        "raw": {"result": "raw"},
        "size": {"field": "size"},
        "mode": {"field": "mode"},
        "array": {"result": "array"},
        "records": {"result": "records"},
        "image": {"result": "image"},
        "columns": {"result": "columns"},
        "items": {"result": "items"},
        "text": {"result": "text"},
        "hex": {"byte_format": "hex"},
        "ascii": {"byte_format": "ascii"},
        "utf-8": {"byte_format": "utf-8"},
    }
    inputs = message.get("json_inputs", [])
    if conversion not in options or type(inputs) is not list:
        raise ValueError("Review the selected conversions.")
    filename = _filename(message.get("filename", target.replace(".", "_")), module)
    function = message.get("function", symbol.split(".")[-1])
    if type(function) is not str or not function:
        raise ValueError("Choose a public Python function name.")
    omitted = message.get("omit", [])
    defaults = message.get("defaults", {})
    required_only = message.get("required_only") is True
    if (
        type(omitted) is not list
        or type(defaults) is not dict
        or (required_only and defaults)
    ):
        raise ValueError("Review optional inputs and defaults.")
    form = _parameters(form, omitted, defaults)
    source = _adapt._render(
        module,
        form,
        function_name=function,
        required_only=required_only,
        json_inputs=inputs,
        **options[conversion],
    )
    if defaults:
        args = ast.parse(source).body[-1].args
        if not defaults.keys() <= {p.arg for p in args.args + args.kwonlyargs}:
            raise ValueError(
                "A default was omitted. Check positional gaps and result conversion."
            )
    if "example" in message:
        case = message["example"]
        if type(case) is dict and set(case) == {"inputs_json", "expected_json"}:
            case = {
                "inputs": _decode(case["inputs_json"], "Example inputs"),
                "expected": _decode(case["expected_json"], "Expected result"),
            }
        if (
            type(case) is not dict
            or set(case) != {"inputs", "expected"}
            or type(case["inputs"]) is not dict
        ):
            raise ValueError("Provide example inputs and an expected scalar result.")
        source = _with_example(source, **case)
    return {"file": filename, "source": source, "function": function}


def _reopen(draft):
    # Never send disk contents to a browser. Reopen only our unchanged review.
    expected = draft["source"].encode()
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(draft["file"], flags), "rb") as saved:
        if (
            not stat.S_ISREG(os.fstat(saved.fileno()).st_mode)
            or saved.read(len(expected) + 1) != expected
        ):
            raise ValueError("Saved file changed. Inspect the edits locally.")
    return draft


class Adaptation:
    def __init__(self):
        self.pending = None
        self.saved = None

    def respond(self, current, message):
        pending, self.pending = self.pending, None
        try:
            if message["action"] == "adapt":
                if "reopen" in message:
                    if not self.saved or message != {
                        "action": "adapt",
                        "reopen": self.saved[0],
                    }:
                        raise ValueError("Reopen the latest saved review only.")
                    return _reopen(self.saved[1])
                draft = _preview(current, message)
                token = secrets.token_hex(16)
                self.pending = token, message, draft
                return {**draft, "review": token}
            if not pending or message != {"action": "save_adapt", "review": pending[0]}:
                raise ValueError("Preview the current wrapper before saving.")
            _, request, draft = pending
            if draft != _preview(current, request):
                raise ValueError("The declaration changed. Preview the wrapper again.")
            with Path(draft["file"]).open(
                "x", encoding="utf-8", newline="\n"
            ) as output:
                output.write(draft["source"])
            self.saved = secrets.token_hex(16), draft
            return {
                "saved": draft["file"],
                "function": draft["function"],
                "reopen": self.saved[0],
            }
        except FileExistsError:
            return {
                "error": "File already exists. Edit the filename or copy the preview."
            }
        except (ValueError, SyntaxError) as exc:
            return {"error": str(exc)[:500]}
        except (KeyError, TypeError, OSError, RecursionError):
            return {
                "error": "Check the selection and working directory before retrying."
            }
