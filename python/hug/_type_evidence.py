"""Bounded, display-only annotation evidence. No runtime object resolution."""

import ast
from importlib.util import resolve_name

from . import _stubs
from ._signatures import _hide_default

_TYPING = {"typing", "typing_extensions", "collections.abc", "builtins"}


def _imports(tree, package):
    result = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                result[alias.asname or root] = alias.name if alias.asname else root
        elif isinstance(node, ast.ImportFrom):
            try:
                module = resolve_name("." * node.level + (node.module or ""), package)
            except ImportError:
                continue
            for alias in node.names:
                result[alias.asname or alias.name] = module + "." + alias.name
    return result


class Scope:
    def __init__(self, tree, module, package, source):
        if extra := getattr(tree, "type_only", None):
            tree = ast.Module(body=[*tree.body, *extra], type_ignores=[])
        self.module = module
        self.source = source
        self.imports = _imports(tree, module if package else module.rpartition(".")[0])
        self.aliases = _stubs.aliases(tree)
        self.classes = {}
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                self.classes[node.name] = node
            elif (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and self.qualified(node.annotation).split(".")[-1] == "TypeAlias"
                and node.value
            ):
                self.aliases[node.target.id] = node.value
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.aliases.pop(target.id, None)

    def qualified(self, node):
        root, dot, tail = ast.unparse(node).partition(".")
        return self.imports.get(root, root) + dot + tail


def _structure(scope, cls):
    bases = {scope.qualified(b).split(".")[-1] for b in cls.bases}
    for dec in cls.decorator_list:
        if (
            scope.qualified(dec.func if isinstance(dec, ast.Call) else dec).split(".")[
                -1
            ]
            == "dataclass"
        ):
            bases.add("dataclass")
    for kind in (
        "Enum",
        "IntEnum",
        "StrEnum",
        "TypedDict",
        "NamedTuple",
        "dataclass",
        "BaseModel",
    ):
        if kind not in bases:
            continue
        if kind.endswith("Enum"):
            names = [
                target.id
                for stmt in cls.body
                if isinstance(stmt, ast.Assign)
                for target in stmt.targets
                if isinstance(target, ast.Name) and not target.id.startswith("_")
            ]
            return {"kind": kind, "members": names[:64]}
        fields = {
            stmt.target.id: ast.unparse(stmt.annotation)
            for stmt in cls.body
            if isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and not stmt.target.id.startswith("_")
            and not _hide_default(stmt.target.id)
        }
        return {"kind": kind, "fields": dict(list(fields.items())[:64])}
    return None


def _args(node):
    return node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]


def _choices(node):
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        if isinstance(node.right, ast.Constant) and node.right.value is None:
            return _choices(node.left)
        if isinstance(node.left, ast.Constant) and node.left.value is None:
            return _choices(node.right)
    if isinstance(node, ast.Subscript) and ast.unparse(node.value) == "Literal":
        values = _args(node)
        if (
            values
            and len(values) <= 64
            and all(
                isinstance(v, ast.Constant) and isinstance(v.value, str) for v in values
            )
        ):
            return list(dict.fromkeys(v.value for v in values))
    return None


class _Expansion:
    def __init__(self, load):
        self.load = load
        self.remaining = 128
        self.origins = []
        self.structures = {}

    def expand(self, node, scope, depth=0):
        self.remaining -= 1
        if depth > 16 or self.remaining < 0:
            raise ValueError

        def child(expr, context=scope):
            return self.expand(expr, context, depth + 1)

        match node:
            case ast.Constant(str() as text):
                if len(text) > 2048:
                    raise ValueError
                return child(ast.parse(text, mode="eval").body)
            case ast.Constant(value=value) if value is None or value is Ellipsis:
                return node
            case ast.Name() | ast.Attribute():
                path = scope.qualified(node)
                module, _, name = path.rpartition(".")
                if module in _TYPING:
                    return ast.Name(id=name, ctx=ast.Load())
                if module:
                    if ast.unparse(node).partition(".")[0] not in scope.imports:
                        return node
                    other = self.load(module)
                    if other is None or (
                        name not in other.aliases
                        and name not in other.classes
                        and name not in other.imports
                    ):
                        return node
                    return child(ast.Name(id=name, ctx=ast.Load()), other)
                if _hide_default(name):
                    return node
                if name in scope.classes:
                    if structure := _structure(scope, scope.classes[name]):
                        self.structures[scope.module + "." + name] = structure
                    return node
                if name in scope.aliases:
                    value = scope.aliases[name]
                    self.origins.append(
                        {"name": scope.module + "." + name, "source": scope.source}
                    )
                    if (
                        isinstance(value, ast.Call)
                        and scope.qualified(value.func).split(".")[-1] == "TypeVar"
                    ):
                        bound = next(
                            (kw.value for kw in value.keywords if kw.arg == "bound"),
                            None,
                        )
                        if bound:
                            return child(bound)
                        if len(value.args) < 3:
                            return node
                        value = ast.Subscript(
                            ast.Name("Union", ast.Load()),
                            ast.Tuple(value.args[1:], ast.Load()),
                            ast.Load(),
                        )
                    return child(value)
                return node
            case ast.BinOp(left, ast.BitOr(), right):
                return ast.BinOp(child(left), ast.BitOr(), child(right))
            case ast.List(elts):
                return ast.List([child(e) for e in elts], ast.Load())
            case ast.Subscript():
                # Generic aliases need substitution. Leave an unknown generic
                # head intact instead of subscripting its expanded union.
                path = scope.qualified(node.value)
                module, _, name = path.rpartition(".")
                base = ast.Name(name, ast.Load()) if module in _TYPING else node.value
                args = _args(node)
                kind = ast.unparse(base)
                if kind == "Literal":
                    if any(
                        not isinstance(v, (ast.Constant, ast.UnaryOp, ast.Attribute))
                        for v in args
                    ):
                        raise ValueError
                    return ast.Subscript(base, node.slice, ast.Load())
                if kind == "Annotated" and args:
                    return child(args[0])
                values = [child(v) for v in args]
                if kind in ("Union", "Optional") and values:
                    if kind == "Optional":
                        values.append(ast.Constant(None))
                    result = values[0]
                    for v in values[1:]:
                        result = ast.BinOp(result, ast.BitOr(), v)
                    return result
                sub = (
                    ast.Tuple(values, ast.Load())
                    if isinstance(node.slice, ast.Tuple)
                    else values[0]
                )
                return ast.Subscript(base, sub, ast.Load())
        raise ValueError


def enrich(item, scopes, load=lambda module: None):
    """Expand only visible signatures. Keep original text and alternatives intact."""
    cache = {}

    def evidence(text, scope):
        key = scope, text
        if key in cache:
            return cache[key]
        info = cache[key] = {}
        if not text or len(text) > 2048:
            return info
        try:
            expansion = _Expansion(load)
            node = expansion.expand(ast.parse(text, mode="eval").body, scope)
            resolved = ast.unparse(node)
            if len(resolved) > 2048:
                return info
            if resolved != text:
                info["resolved"] = resolved
            if choices := _choices(node):
                info["choices"] = choices
            if expansion.origins:
                info["aliases"] = expansion.origins
            if expansion.structures:
                info["structures"] = expansion.structures
        except (ValueError, SyntaxError, RecursionError, OverflowError):
            pass
        return info

    for symbol in item["symbols"]:
        if not symbol["signature"]:
            continue
        scope = scopes.get((symbol.get("defined_in", item["name"]), symbol["source"]))
        if scope is None:
            continue
        for variant in [symbol, *symbol.get("variants", ())]:
            for param in variant["parameters"]:
                param.update(evidence(param["annotation"], scope))
            if info := evidence(variant["returns"], scope):
                variant["return_type"] = info
