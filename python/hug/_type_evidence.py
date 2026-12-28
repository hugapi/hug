"""Bounded, static annotation evidence. No runtime object resolution."""

import ast
from importlib.util import resolve_name

from . import _stubs, _typed_dict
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
        self.parameters = {}
        self.shadowed = set()
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                self.shadowed.add(node.name)
            if isinstance(node, ast.Assign):
                self.shadowed.update(
                    t.id for t in node.targets if isinstance(t, ast.Name)
                )
            if hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
                self.parameters[node.name.id] = node.type_params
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


def _union(values):
    result = values[0]
    for value in values[1:]:
        result = ast.BinOp(result, ast.BitOr(), value)
    return result


def _variable(scope, name, call):
    """Recognize an explicit typing declaration, never a name convention."""
    root = ast.unparse(call.func).partition(".")[0]
    if (
        root not in scope.imports
        or root in scope.shadowed
        or scope.qualified(call.func)
        not in ("typing.TypeVar", "typing_extensions.TypeVar")
        or not call.args
        or not isinstance(call.args[0], ast.Constant)
        or call.args[0].value != name
        or len(call.args) == 2
    ):
        raise ValueError
    options = {kw.arg: kw.value for kw in call.keywords}
    if len(options) != len(call.keywords) or options.keys() - {
        "bound",
        "default",
        "covariant",
        "contravariant",
        "infer_variance",
    }:
        raise ValueError
    variance = [
        v
        for k, v in options.items()
        if k in {"covariant", "contravariant", "infer_variance"}
    ]
    if (
        any(
            not isinstance(v, ast.Constant) or type(v.value) is not bool
            for v in variance
        )
        or sum(v.value for v in variance) > 1
    ):
        raise ValueError
    bound = options.get("bound")
    constraints = call.args[1:]
    if bound and constraints:
        raise ValueError
    return bound, constraints


class _Bindings:
    """Legacy aliases bind in first-use order. New aliases declare their order."""

    def __init__(self, scope, name, values):
        self.values = values
        self.names = {}
        self.explicit = name in scope.parameters
        if self.explicit:
            for param in scope.parameters[name]:
                if not isinstance(param, ast.TypeVar) or param.bound:
                    raise ValueError
                self.names[scope.module, param.name] = len(self.names)

    def lookup(self, scope, name):
        key = scope.module, name
        if not self.explicit:
            self.names.setdefault(key, len(self.names))
        if key in self.names:
            index = self.names[key]
            if index >= len(self.values):
                raise ValueError
            return self.values[index]


class _Expansion:
    def __init__(self, load):
        self.load = load
        self.remaining = 128
        self.origins = []
        self.structures = {}

    def insert(self, actual):
        # Repeated parameters can otherwise double an already expanded tree.
        for _ in ast.walk(actual):
            self.remaining -= 1
            if self.remaining < 0:
                raise ValueError
        return actual

    def head(self, node, scope, depth):
        """Follow explicit imports only, preserving an unknown generic head."""
        while True:
            if depth > 16 or self.remaining < 0:
                raise ValueError
            if not isinstance(node, (ast.Name, ast.Attribute)) or any(
                not part.isidentifier() for part in ast.unparse(node).split(".")
            ):
                raise ValueError
            path = scope.qualified(node)
            module, _, name = path.rpartition(".")
            if not module or module in _TYPING:
                return scope, path
            if ast.unparse(node).partition(".")[0] not in scope.imports:
                return None, path
            scope = self.load(module)
            if scope is None:
                return None, path
            node = ast.Name(name, ast.Load())
            depth += 1
            self.remaining -= 1

    def expand(self, node, scope, depth=0, bindings=None):
        self.remaining -= 1
        if depth > 16 or self.remaining < 0:
            raise ValueError

        def child(expr, context=scope):
            return self.expand(expr, context, depth + 1, bindings)

        match node:
            case ast.Constant(str() as text):
                if len(text) > 2048:
                    raise ValueError
                return child(ast.parse(text, mode="eval").body)
            case ast.Constant(value=value) if value is None or value is Ellipsis:
                return node
            case ast.Name() | ast.Attribute():
                if (
                    bindings
                    and bindings.explicit
                    and isinstance(node, ast.Name)
                    and (actual := bindings.lookup(scope, node.id)) is not None
                ):
                    return self.insert(actual)
                owner, path = self.head(node, scope, depth)
                module, _, name = path.rpartition(".")
                if module in _TYPING:
                    return ast.Name(id=name, ctx=ast.Load())
                if owner is None or _hide_default(name):
                    return node
                scope = owner
                if name in scope.classes:
                    result = ast.Name(name, ast.Load())
                    if structure := _structure(scope, scope.classes[name]):
                        self.structures[scope.module + "." + name] = structure
                        if structure["kind"] == "TypedDict":
                            result.typed_dict = scope, scope.classes[name]
                    return result
                if name in scope.aliases:
                    value = scope.aliases[name]
                    origin = {"name": scope.module + "." + name, "source": scope.source}
                    self.origins.append(origin)
                    if isinstance(value, ast.Call):
                        if scope.qualified(value.func) in {
                            "typing.TypedDict",
                            "typing_extensions.TypedDict",
                        }:
                            self.structures[scope.module + "." + name] = {
                                "kind": "TypedDict"
                            }
                            return ast.Name(name, ast.Load())
                        bound, constraints = _variable(scope, name, value)
                        if bindings:
                            if bound or constraints:
                                raise ValueError
                            if (actual := bindings.lookup(scope, name)) is not None:
                                return self.insert(actual)
                        if not bound and not constraints:
                            free = ast.Name(name, ast.Load())
                            free.variable = scope.module + "." + name
                            return free
                        options = [
                            child(v, scope) for v in ([bound] if bound else constraints)
                        ]
                        if any(
                            hasattr(n, "variable") for v in options for n in ast.walk(v)
                        ):
                            raise ValueError
                        if bound:
                            origin["bound"] = ast.unparse(options[0])
                            return options[0]
                        origin["constraints"] = [ast.unparse(v) for v in options]
                        return _union(options)
                    if scope.parameters.get(name):
                        raise ValueError
                    return child(value, scope)
                return node
            case ast.BinOp(left, ast.BitOr(), right):
                return ast.BinOp(child(left), ast.BitOr(), child(right))
            case ast.List(elts):
                return ast.List([child(e) for e in elts], ast.Load())
            case ast.Subscript():
                owner, path = self.head(node.value, scope, depth)
                module, _, name = path.rpartition(".")
                base = ast.Name(name, ast.Load()) if module in _TYPING else node.value
                args = _args(node)
                kind = ast.unparse(base)
                if kind == "Literal":
                    if len(args) > 64 or any(
                        not isinstance(v, (ast.Constant, ast.UnaryOp, ast.Attribute))
                        for v in args
                    ):
                        raise ValueError
                    return ast.Subscript(base, node.slice, ast.Load())
                if kind == "Annotated" and args:
                    return child(args[0])
                values = [child(v) for v in args]
                if owner and not module and not _hide_default(name):
                    if name in owner.classes:
                        if structure := _structure(owner, owner.classes[name]):
                            structure["source"] = owner.source
                            self.structures[owner.module + "." + name] = structure
                    elif name in owner.aliases:
                        formal = _Bindings(owner, name, values)
                        origin = {
                            "name": owner.module + "." + name,
                            "source": owner.source,
                        }
                        self.origins.append(origin)
                        result = self.expand(
                            owner.aliases[name], owner, depth + 1, formal
                        )
                        if not values or len(formal.names) != len(values):
                            raise ValueError
                        arguments = [ast.unparse(v) for v in values]
                        if sum(map(len, arguments)) > 2048:
                            raise ValueError
                        origin["arguments"] = arguments
                        return result
                if kind in ("Union", "Optional") and values:
                    if kind == "Optional":
                        values.append(ast.Constant(None))
                    return _union(values)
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

    def evidence(text, scope, *, input_field=False):
        key = scope, text, input_field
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
            # A spelling shared with an unresolved name or another declaration
            # is ambiguous for consumers of the rendered annotation.
            names = {}
            for part in ast.walk(node):
                if isinstance(part, ast.Name):
                    names.setdefault(part.id, set()).add(
                        getattr(part, "variable", None)
                    )
            variables = sorted(
                k for k, v in names.items() if len(v) == 1 and None not in v
            )
            if variables:
                info["type_variables"] = variables
            if resolved != text:
                info["resolved"] = resolved
            if choices := _choices(node):
                info["choices"] = choices
            if expansion.origins:
                info["aliases"] = expansion.origins
            if expansion.structures:
                info["structures"] = expansion.structures
                if input_field and any(
                    s["kind"] == "TypedDict" for s in expansion.structures.values()
                ):
                    info.update(_typed_dict.evidence(node))
        except (ValueError, SyntaxError, RecursionError, OverflowError):
            pass
        return info

    for symbol in item["symbols"]:
        if not symbol["signature"]:
            continue
        declaration = symbol.get(
            "declaration_module", symbol.get("defined_in", item["name"])
        )
        scope = scopes.get((declaration, symbol["source"]))
        if scope is None:
            continue
        for variant in [symbol, *symbol.get("variants", ())]:
            for param in variant["parameters"]:
                param.update(evidence(param["annotation"], scope, input_field=True))
            if info := evidence(variant["returns"], scope):
                variant["return_type"] = info
