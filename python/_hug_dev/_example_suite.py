"""Named, public JSON assertions for version 1 interface fixtures."""

import ast
import json
import re

from . import _stubs
from ._example_runs import _literal
from ._page_case import _public, _text

ADAPTERS = ("python", "cli", "tui", "flutter", "flutter_web", "http", "mcp")
EMPTY = b'{"version":1,"cases":[]}'


def adapter_choices(choices):
    return (
        list(ADAPTERS) if choices == "ALL" else (choices or "python cli http").split()
    )


def standalone_assertions(source, name):
    """Only bare operations and the reviewed example chain can promise a handler error."""
    functions = [
        node
        for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]
    if len(functions) != 1:
        raise ValueError("Select one standalone function for expected failures.")
    for expr in functions[0].decorator_list:
        while (
            isinstance(expr, ast.Call)
            and isinstance(expr.func, ast.Attribute)
            and expr.func.attr in ("named", "raises", "returns")
        ):
            expr = expr.func.value
        if not (
            isinstance(expr, ast.Call)
            and isinstance(expr.func, ast.Attribute)
            and expr.func.attr == "example"
            and isinstance(expr.func.value, ast.Name)
            and expr.func.value.id == "hug"
        ):
            raise ValueError(
                "Replay expected failures on a standalone function with only example decorators."
            )


def check_source(source, name, stub, fields):
    """Check suite restrictions without rewriting the source or its line numbers."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        raise ValueError("Check the source syntax.") from None
    for keyword in ast.walk(tree):
        if isinstance(keyword, ast.keyword) and keyword.arg == "provide":
            providers = keyword.value
            if not isinstance(providers, ast.Dict) or any(
                not isinstance(item, ast.Name) or item.id == name
                for item in providers.values
            ):
                raise ValueError(
                    "Choose a standalone function outside provider bindings."
                )
    if stub is None:
        return
    try:
        (fn,) = _stubs.overloads(tree, name)
        declarations = ast.parse(stub)
        (hint,) = _stubs.overloads(declarations, name)
        if type(fn) is not type(hint) or hint.decorator_list:
            raise ValueError
        params = list(_stubs.parameters(fn))
        hints = list(_stubs.parameters(hint))
        if [p[:3] for p in params] != [p[:3] for p in hints]:
            raise ValueError
        if fn.args.vararg or fn.args.kwarg:
            raise ValueError
        # A control inferred from a default is insufficient. Require the
        # inspection of these exact bytes to have applied each missing hint.
        applied = {
            field["name"] for field in fields if field.get("type_source") == "adjacent"
        }
        for (key, _, _, inline), (*_, annotation) in zip(params, hints):
            if inline is None and annotation is not None and key not in applied:
                raise ValueError
    except (SyntaxError, ValueError, TypeError, RecursionError):
        raise ValueError(
            "Use one matching adjacent stub with simple input types."
        ) from None


def public_value(value, depth=0):
    if depth > 12:
        raise ValueError("Use at most twelve levels of JSON.")
    if isinstance(value, dict):
        for key, item in value.items():
            if not _public(key) or not _text(key):
                raise ValueError("Use public, nonsensitive object keys.")
            public_value(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            public_value(item, depth + 1)
    else:
        _literal(value)
        if isinstance(value, str) and not _text(value):
            raise ValueError("Use synthetic public text.")


_SCALARS = {"str": (str,), "bool": (bool,), "int": (int,), "float": (int, float)}


def check_fields(fields):
    """Check the static suite signature before collecting any public values."""
    for field in fields:
        key = field["name"]
        if not _public(key):
            raise ValueError("Check public scalar fields. Avoid sensitive parameters.")
        kind = (field["type"] or "").removesuffix(" | None")
        if (
            field["binding"] not in ("positional_or_keyword", "keyword_only")
            or not field["control"]
            or not (
                kind in _SCALARS
                or field["type"] == "list[str]"
                or (kind.startswith("Literal[") and field["choices"])
            )
        ):
            raise ValueError(
                f"Unsupported parameter {key!a}. Use named scalar, string Literal "
                "or list[str] inputs."
            )


def _accepts(field, value):
    if value is None:
        return field["control"].startswith("nullable_")
    if field["choices"]:
        return type(value) is str and value in field["choices"]
    if field["type"] == "list[str]":
        return type(value) is list and all(type(item) is str for item in value)
    return type(value) in _SCALARS[field["type"].removesuffix(" | None")]


def validate(case, description, previous):
    if set(case) != {"name", "inputs", "expect", "adapters"}:
        raise ValueError("Give a name, inputs, expect and adapters.")
    label, inputs, adapters = case["name"], case["inputs"], case["adapters"]
    if (
        type(label) is not str
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", label)
        or not _text(label)
        or type(inputs) is not dict
        or type(adapters) is not list
        or not adapters
        or not all(item in ADAPTERS for item in adapters)
        or len(set(adapters)) != len(adapters)
    ):
        raise ValueError("Use a public name, named inputs and distinct suite adapters.")
    if any(
        label in (other.get("name"), other.get("id")) or inputs == other["inputs"]
        for other in [*description["examples"]["cases"], *previous]
    ):
        raise ValueError("Choose distinct names and inputs for public examples.")
    fields = description["fields"]
    check_fields(fields)
    if description["warnings"] or not description["public"]:
        raise ValueError("Choose a public function with a clear static signature.")
    if inputs.keys() - {f["name"] for f in fields}:
        raise ValueError("Use only named parameters from this signature.")
    for field in fields:
        key = field["name"]
        if key not in inputs:
            if field["required"]:
                raise ValueError(f"Provide a value for {key!a}.")
        elif not _accepts(field, inputs[key]):
            raise ValueError(f"Match {key!a} to its declared type and choices.")
    if "cli" in adapters and any(value == [] for value in inputs.values()):
        raise ValueError("Choose a nonempty list for repeated CLI options.")
    if len(json.dumps(case).encode()) > 65536:
        raise ValueError("Limit a public case to 64 KiB.")
    public_value(inputs)
    expected = case["expect"]
    # Locale formatters separate amounts and currency with a nonbreaking
    # space. Screen it as whitespace, but compare the exact original text.
    if isinstance(expected, str):
        _literal(expected)
        expected = expected.replace("\u00a0", " ")
    public_value(expected)


def observe():
    """Compare one deliberate in-memory HTTP submission, withholding unexpected text."""
    import os
    import sys
    from pathlib import Path

    from . import _worker
    from ._fixtures import _equal, _json
    from ._providers import is_provider
    from ._registry import declarations as bindings

    with os.fdopen(os.dup(1), "wb") as receipt:
        os.dup2(2, 1)
        case = json.load(sys.stdin)
        module = _worker._load(Path("case.py").resolve())
        function, _ = _worker._select(module, "serve", sys.argv[1])[0]
        if is_provider(bindings(module), function):
            raise ValueError
        status, media, body = _worker.fixture_http(function, json.dumps(case["inputs"]))
        if status != 200 or media.split(";")[0] != "application/json":
            raise ValueError
        result = _json(body)
        passed = _equal(result, case["expect"])
        observed = {"kind": "withheld"}
        if (
            passed
            or result is None
            or type(result) in (float, bool)
            or (type(result) is int and -(1 << 63) <= result < 1 << 63)
        ):
            observed = {"kind": "returns", "value": result}
        receipt.write(json.dumps([passed, observed]).encode())


if __name__ == "__main__":
    observe()
