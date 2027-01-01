"""Data-only inputs for a bounded subset of class-style TypedDicts."""

import ast
import json
import math

from ._signatures import _hide_default


def _typing(scope, node):
    root = ast.unparse(node).partition(".")[0]
    module, _, name = scope.qualified(node).rpartition(".")
    if (
        root in scope.imports
        and root not in scope.shadowed
        and module in {"typing", "typing_extensions"}
    ):
        return name


def _unquote(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if len(node.value) > 2048:
            raise ValueError
        return ast.parse(node.value, mode="eval").body
    return node


def _shape(scope, node, depth=0):
    if depth > 8:
        raise ValueError
    node = _unquote(node)

    def child(part):
        return _shape(scope, part, depth + 1)

    def builtin(part):
        return (
            isinstance(part, ast.Name)
            and part.id not in scope.shadowed
            and part.id not in scope.imports
        )

    if builtin(node) and node.id in {"str", "int", "float", "bool"}:
        return {"type": node.id}
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        for part, other in ((node.left, node.right), (node.right, node.left)):
            if isinstance(other, ast.Constant) and other.value is None:
                return dict(child(part), nullable=True)
    if isinstance(node, ast.Subscript):
        name = _typing(scope, node.value)
        if name == "Optional":
            return dict(child(node.slice), nullable=True)
        if name == "Literal":
            items = (
                node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            )
            if 0 < len(items) <= 64 and all(
                isinstance(v, ast.Constant) and type(v.value) is str for v in items
            ):
                return {"type": "str", "choices": [v.value for v in items]}
        if name == "List" or builtin(node.value) and node.value.id == "list":
            return {"type": "list", "items": child(node.slice)}
    raise ValueError


class _UnsupportedField(ValueError):
    """A diagnostic naming only a checked public field."""


def _schema(scope, cls):
    """Never promote a partial, redacted or merely similarly named class."""
    if (
        len(cls.bases) != 1
        or _typing(scope, cls.bases[0]) != "TypedDict"
        or cls.decorator_list
        or getattr(cls, "type_params", ())
    ):
        raise ValueError
    total = True
    for kw in cls.keywords:
        if (
            kw.arg != "total"
            or not isinstance(kw.value, ast.Constant)
            or type(kw.value.value) is not bool
        ):
            raise ValueError
        total = kw.value.value
    fields = {}
    for stmt in cls.body:
        if isinstance(stmt, ast.Pass) or (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and (stmt.value.value is Ellipsis or isinstance(stmt.value.value, str))
        ):
            continue
        if (
            not isinstance(stmt, ast.AnnAssign)
            or not isinstance(stmt.target, ast.Name)
            or stmt.value
        ):
            raise ValueError
        key = stmt.target.id
        if (
            key.startswith("_")
            or _hide_default(key)
            or key in fields
            or len(fields) >= 64
        ):
            raise ValueError
        if len(ast.unparse(stmt.annotation)) > 2048:
            raise ValueError
        annotation = _unquote(stmt.annotation)
        required = total
        if isinstance(annotation, ast.Subscript):
            marker = _typing(scope, annotation.value)
            if marker in {"Required", "NotRequired"}:
                required = marker == "Required"
                annotation = annotation.slice
        try:
            fields[key] = dict(_shape(scope, annotation), required=required)
        except (ValueError, SyntaxError, RecursionError):
            raise _UnsupportedField(f"Unsupported annotation for {key}.") from None
    return fields


def evidence(node):
    if not hasattr(node, "typed_dict"):
        return {
            "input_issue": "Only direct class-style TypedDict inputs are supported."
        }
    try:
        return {"typed_dict": _schema(*node.typed_dict)}
    except _UnsupportedField as exc:
        return {"input_issue": str(exc)}
    except (ValueError, SyntaxError, RecursionError):
        return {"input_issue": "Unsupported TypedDict declaration."}


def _distinct(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


_TYPES = {"str": str, "bool": bool, "int": int, "float": float, "list": list}


def _check(value, shape, path):
    if value is None and shape.get("nullable"):
        return
    kind = shape["type"]
    valid = type(value) is _TYPES[kind]
    if kind == "float":
        valid = type(value) is int or valid and math.isfinite(value)
    if not valid:
        raise ValueError(f"Expected {kind} for {path}.")
    if "choices" in shape and value not in shape["choices"]:
        raise ValueError(f"{path} needs one of the declared choices.")
    if kind == "list":
        for index, item in enumerate(value):
            _check(item, shape["items"], f"{path}[{index}]")


def convert(raw, fields):
    try:
        value = json.loads(raw, object_pairs_hook=_distinct)
    except (ValueError, RecursionError):
        raise ValueError("Enter a JSON object with distinct keys.") from None
    if not isinstance(value, dict):
        raise ValueError("Enter a JSON object.")  # noqa: TRY004 - invalid JSON input
    if value.keys() - fields.keys():
        raise ValueError("Use only the declared TypedDict keys.")
    for name, shape in fields.items():
        if name in value:
            _check(value[name], shape, name)
        elif shape["required"]:
            raise ValueError(f"Missing required key {name}.")
    return value


def _property(shape):
    kind = {
        "str": "string",
        "bool": "boolean",
        "int": "integer",
        "float": "number",
        "list": "array",
    }[shape["type"]]
    nullable = shape.get("nullable")
    result = {"type": [kind, "null"] if nullable else kind}
    if "items" in shape:
        result["items"] = _property(shape["items"])
    if "choices" in shape:
        result["enum"] = list(dict.fromkeys(shape["choices"]))
        if nullable:
            result["enum"].append(None)
    return result


def schema(fields):
    """Project the same checked keys to JSON Schema for both service transports."""
    return {
        "properties": {name: _property(shape) for name, shape in fields.items()},
        "required": [name for name, shape in fields.items() if shape["required"]],
        "additionalProperties": False,
    }
