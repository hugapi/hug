"""Advisory method inputs from ordinary Python declarations. Never bind a descriptor."""

import ast
import os
import stat
import types


def _annotations(code):
    # Parse only regular, bounded .py files. inspect.getsource can call custom
    # loaders, and Python 3.14 may execute code on reading __annotations__.
    path = code.co_filename
    if not path.endswith(".py") or not os.path.isabs(path):
        return {}
    limit = 2 * 1024**2
    try:
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return {}
        with open(path, "rb") as source:
            data = source.read(limit + 1)
        if len(data) > limit:
            return {}
        tree = ast.parse(data)
    except (OSError, SyntaxError, ValueError, RecursionError):
        return {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        first = node.decorator_list[0] if node.decorator_list else node
        if node.name == code.co_name and first.lineno == code.co_firstlineno:
            args = node.args
            return {
                p.arg: p.annotation
                for p in (*args.posonlyargs, *args.args, *args.kwonlyargs)
            }
    return {}


def _simple_types(node):
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _simple_types(node.left) + _simple_types(node.right)
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id
        in (
            "list",
            "dict",
            "tuple",
            "set",
            "frozenset",
        )
    ):
        return [node.value.id]
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return [node.attr]
    if isinstance(node, ast.Constant) and type(node.value) is str:
        if len(node.value) > 512:
            return []
        try:
            parsed = ast.parse(node.value, mode="eval").body
        except (SyntaxError, ValueError, RecursionError):
            return []
        if not isinstance(parsed, ast.Constant):
            return _simple_types(parsed)
    return []


def suggestions(member, values, public):
    offset = int(type(member) is not staticmethod)
    if type(member) in (staticmethod, classmethod):
        member = member.__func__
    if type(member) is not types.FunctionType:
        return []
    code = member.__code__
    annotations = _annotations(code)
    parameters = code.co_varnames[offset : code.co_argcount + code.co_kwonlyargcount]
    result = []
    for parameter in parameters[:32]:
        if not public(parameter):
            continue
        names = {
            name
            for name in _simple_types(annotations.get(parameter))
            if public(name) and name not in ("Any", "object")
        }
        if not names:
            continue
        matches = []
        for token, (value, _) in values.items():
            for base in type.__dict__["__mro__"].__get__(type(value)):
                name = type.__dict__["__name__"].__get__(base)
                if type(name) is str and name in names:
                    matches.append(token)
                    break
        result.append(
            {
                "parameter": parameter,
                "type": " | ".join(sorted(names)),
                "tokens": matches,
            }
        )
    return result
