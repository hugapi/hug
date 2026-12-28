"""Advisory method inputs from ordinary Python declarations. Never bind a descriptor."""

import ast
import os
import stat
import types


def declaration(code):
    # Parse only regular, bounded .py files. inspect.getsource can call custom
    # loaders, and Python 3.14 may execute code on reading __annotations__.
    path = code.co_filename
    if not path.endswith(".py") or not os.path.isabs(path):
        return None
    limit = 2 * 1024**2
    try:
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return None
        with open(path, "rb") as source:
            data = source.read(limit + 1)
        if len(data) > limit:
            return None
        tree = ast.parse(data.decode("utf-8-sig"))
    except (OSError, SyntaxError, ValueError, RecursionError):
        return None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        first = node.decorator_list[0] if node.decorator_list else node
        if node.name == code.co_name and first.lineno == code.co_firstlineno:
            return node
    return None


def python_method(member):
    bound = type(member) is not staticmethod
    if type(member) is staticmethod or type(member) is classmethod:
        member = member.__func__
    if type(member) is not types.FunctionType:
        return None, bound
    return declaration(member.__code__), bound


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
    node, bound = python_method(member)
    if node is None:
        return []
    args = node.args
    parameters = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    result = []
    for field in parameters[bound:][:32]:
        parameter = field.arg
        if not public(parameter):
            continue
        names = {
            name
            for name in _simple_types(field.annotation)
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


def reference_types(annotation):
    """Recognize whole unions of plain types, leaving protocols and aliases open."""
    if not annotation or len(annotation) > 512:
        return []
    try:
        root = ast.parse(annotation, mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        return []

    names = set()
    todo = [root]
    while todo:
        node = todo.pop()
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            todo.extend((node.left, node.right))
        elif isinstance(node, ast.Constant) and node.value is None:
            names.add("NoneType")
        elif isinstance(node, ast.Subscript) and (
            isinstance(node.value, ast.Name)
            and node.value.id == "Optional"
            or isinstance(node.value, ast.Attribute)
            and node.value.attr == "Optional"
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "typing"
        ):
            names.add("NoneType")
            todo.append(node.slice)
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id in ("tuple", "list", "dict", "set", "frozenset")
        ):
            names.add(node.value.id)
        elif isinstance(node, ast.Name) and node.id in (
            "str",
            "bool",
            "int",
            "float",
            "complex",
            "bytes",
            "bytearray",
            "tuple",
            "list",
            "dict",
            "set",
            "frozenset",
        ):
            names.add(node.id)
        else:
            return []
    if "complex" in names:
        names.add("float")
    if "float" in names:
        names.add("int")
    if "int" in names:
        names.add("bool")
    return sorted(names)
