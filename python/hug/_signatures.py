"""Trusted runtime inspection only. Static tools never call these helpers."""

import ast
import inspect
import operator
import sys
import typing
from functools import partial, reduce
from pathlib import Path

if sys.version_info >= (3, 14):
    from annotationlib import Format


def shape(fn) -> inspect.Signature:
    """Inspect call structure without requiring annotation names to resolve.

    CPython can execute deferred annotation code even for STRING format.
    Use this only after the user has selected trusted runtime inspection.
    """
    if sys.version_info >= (3, 14):
        return inspect.signature(fn, annotation_format=Format.STRING)
    return inspect.signature(fn)


def _public_strings(fn, strings):
    # Match inspect.signature(eval_str=True) for ordinary Python functions.
    # Explicit __signature__ objects already describe the intended interface.
    source = inspect.unwrap(fn, stop=lambda f: hasattr(f, "__signature__"))
    if getattr(source, "__signature__", None) is not None:
        return {}
    if isinstance(source, partial):
        return _public_strings(source.func, strings)
    if not inspect.isroutine(source):
        source = source.__init__ if inspect.isclass(source) else source.__call__

    def public():
        pass

    public.__annotations__ = strings
    return inspect.get_annotations(
        public, globals=getattr(source, "__globals__", {}), eval_str=True
    )


def _runtime_signature(fn) -> inspect.Signature:
    """Keep private parameters for binding while ignoring their annotations."""
    if sys.version_info >= (3, 14):
        # Preserve actual types (including local aliases) when available.
        # Unresolved private names may become ForwardRefs, which we discard.
        sig = inspect.signature(fn, annotation_format=Format.FORWARDREF)
    else:
        sig = inspect.signature(fn)

    replacements = {}
    strings = {}
    for name, param in sig.parameters.items():
        if name.startswith("_"):
            replacements[name] = inspect.Parameter.empty
        elif isinstance(param.annotation, str):
            strings[name] = param.annotation
    if isinstance(sig.return_annotation, str):
        strings["return"] = sig.return_annotation
    if strings:
        replacements.update(_public_strings(fn, strings))
    if not replacements:
        return sig
    return sig.replace(
        parameters=[
            p.replace(annotation=replacements[name]) if name in replacements else p
            for name, p in sig.parameters.items()
        ],
        return_annotation=replacements.get("return", sig.return_annotation),
    )


def _hide_default(name):
    return _sensitive(name) or "key" in name.lower().replace(".", "_").split("_")


def _sensitive(name):
    lower = name.lower().replace(".", "_")
    return any(
        word in lower
        for word in (
            "password",
            "token",
            "secret",
            "credential",
            "api_key",
            "apikey",
            "passphrase",
            "passcode",
            "passwd",
        )
    ) or any(word in lower.split("_") for word in ("pin", "otp", "pwd"))


# No eval, target globals, user objects or dynamic imports in stub annotations.
# A small vocabulary gives adapters concrete Python data types. All other
# expressions stay visible in the original declarations.
_SCALARS = {t.__name__: t for t in (str, bool, int, float, complex, bytes)}
_CONTAINERS = {
    "list": list,
    "set": set,
    "frozenset": frozenset,
    "tuple": tuple,
    "dict": dict,
}
_CONTAINERS.update({name.title(): t for name, t in _CONTAINERS.items()})
_CONTAINERS["FrozenSet"] = frozenset
_EMPTY = inspect.Parameter.empty


def _annotation(node, aliases, seen=frozenset()):
    if node is None:
        return _EMPTY
    if isinstance(node, ast.Constant):
        if node.value is None:
            return type(None)
        if isinstance(node.value, str):
            return _annotation(ast.parse(node.value, mode="eval").body, aliases, seen)
    if isinstance(node, ast.Name):
        name = node.id
        if name in aliases and name not in seen:
            return _annotation(aliases[name], aliases, seen | {name})
        if name in _SCALARS:
            return _SCALARS[name]
        if name in _CONTAINERS:
            return _CONTAINERS[name]
        if name == "SupportsIndex":
            return int
        if name == "SupportsFloat":
            return float
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id in ("typing", "typing_extensions", "builtins")
    ):
        return _annotation(ast.Name(id=node.attr, ctx=ast.Load()), {}, seen)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = _annotation(node.left, aliases, seen)
        right = _annotation(node.right, aliases, seen)
        if {ast.unparse(node.left), ast.unparse(node.right)} == {
            "SupportsFloat",
            "SupportsIndex",
        }:
            return float
        return left | right
    if isinstance(node, ast.Subscript):
        base = node.value
        if isinstance(base, ast.Name) and base.id in aliases:
            base = aliases[base.id]
        name = (
            ast.unparse(base).removeprefix("typing.").removeprefix("typing_extensions.")
        )
        items = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if name == "Literal":
            values = tuple(ast.literal_eval(i) for i in items)
            if values and all(
                type(v) in (int, str, bool, bytes, type(None)) for v in values
            ):
                return typing.Literal[values]
        elif name == "Annotated" and len(items) > 1:
            metadata = tuple(ast.literal_eval(i) for i in items[1:])
            if all(
                type(v) in (int, str, float, bool, bytes, type(None)) for v in metadata
            ):
                return typing.Annotated[_annotation(items[0], aliases, seen), *metadata]
        elif name == "Optional" and len(items) == 1:
            return _annotation(items[0], aliases, seen) | None
        elif name == "Union":
            return reduce(operator.or_, (_annotation(i, aliases, seen) for i in items))
        elif name in _CONTAINERS:
            container = _CONTAINERS[name]
            if container is tuple or len(items) == (2 if container is dict else 1):
                types = tuple(
                    ...
                    if isinstance(i, ast.Constant) and i.value is ...
                    else _annotation(i, aliases, seen)
                    for i in items
                )
                return container[types]
    raise ValueError


def _parameters(node):
    """Yield name, kind, default presence and annotation in binding order."""
    args = node.args
    positional = args.posonlyargs + args.args
    p = inspect.Parameter
    for index, arg in enumerate(positional):
        kind = (
            p.POSITIONAL_ONLY
            if index < len(args.posonlyargs)
            else p.POSITIONAL_OR_KEYWORD
        )
        yield (
            arg.arg,
            kind,
            index >= len(positional) - len(args.defaults),
            arg.annotation,
        )
    if args.vararg:
        yield args.vararg.arg, p.VAR_POSITIONAL, False, args.vararg.annotation
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        yield arg.arg, p.KEYWORD_ONLY, default is not None, arg.annotation
    if args.kwarg:
        yield args.kwarg.arg, p.VAR_KEYWORD, False, args.kwarg.annotation


def _matches(node, sig, bound, constructor):
    fields = list(_parameters(node))
    if bound:
        fields = fields[1:]
    if len(fields) != len(sig.parameters):
        return None
    expressions = {}
    for param, (name, kind, optional, expr) in zip(sig.parameters.values(), fields):
        if (
            param.kind != kind
            or (param.default is not _EMPTY) != optional
            or (kind != param.POSITIONAL_ONLY and name != param.name)
        ):
            return None
        if not param.name.startswith("_"):
            expressions[param.name] = expr
    if not constructor:
        expressions["return"] = node.returns
    return expressions


def _merge(fn, sig, info):
    from . import _stubs

    module = getattr(fn, "__module__", None)
    name = getattr(fn, "__qualname__", None)
    if (
        not module
        or not name
        or "<" in name
        or getattr(fn, "__signature__", None) is not None
    ):
        return sig
    file = getattr(sys.modules.get(module), "__file__", None)
    source = Path(file) if file else None
    if source and module in ("_hug_target", "__main__"):
        module = source.stem
    path = _stubs.find_stub(module, source)
    if not path:
        return sig
    info["source"] = _stubs.provenance(path)
    tree = _stubs.parse_stub(path)
    constructor = inspect.isclass(fn)
    if constructor:
        name += ".__init__"
    declarations = _stubs.overloads(tree, name)
    diagnostics = info["diagnostics"]
    if not declarations:
        diagnostics.append(f"No declaration for {name} in the selected stub.")
        return sig
    info["overloads"] = _stubs.alternatives(tree, name)
    bound = constructor or inspect.ismethod(fn)
    matches = [_matches(node, sig, bound, constructor) for node in declarations]
    if None in matches:
        diagnostics.append(
            "Stub parameter names, kinds or required inputs differ. Kept the runtime signature."
        )
        return sig
    aliases = _stubs.aliases(tree)
    updates = {}
    for key in matches[0]:
        try:
            values = [_annotation(m[key], aliases) for m in matches]
        except (ValueError, SyntaxError, TypeError, RecursionError, OverflowError):
            diagnostics.append(
                f"{key} has an unsupported stub type. See the original declaration."
            )
            continue
        annotation = values[0]
        if any(value != annotation for value in values):
            diagnostics.append(f"{key} varies by overload. No alternative selected.")
        elif key in info["annotations"]:
            actual = (
                sig.return_annotation
                if key == "return"
                else sig.parameters[key].annotation
            )
            if (
                annotation is not _EMPTY
                and actual is not annotation
                and type(actual) is type
            ):
                diagnostics.append(
                    f"{key} already has a different inline type. Kept the inline annotation."
                )
        elif annotation is not _EMPTY:
            updates[key] = annotation
            info["annotations"][key] = info["source"]
    return sig.replace(
        parameters=[
            p.replace(annotation=updates[p.name]) if p.name in updates else p
            for p in sig.parameters.values()
        ],
        return_annotation=updates.get("return", sig.return_annotation),
    )


def resolve(fn) -> tuple[inspect.Signature, dict]:
    """Trusted inspection with per-field origins and inert stub alternatives."""
    sig = _runtime_signature(fn)
    annotations = {
        p.name: "inline" for p in sig.parameters.values() if p.annotation is not _EMPTY
    }
    if sig.return_annotation is not _EMPTY:
        annotations["return"] = "inline"
    info = {
        "source": "runtime",
        "annotations": annotations,
        "overloads": [],
        "diagnostics": [],
    }
    try:
        sig = _merge(fn, sig, info)
    except (OSError, SyntaxError, ValueError, RecursionError, OverflowError):
        info["diagnostics"].append(
            "Could not read the stub. Check its syntax and file permissions."
        )
    return sig, info


def signature(fn) -> inspect.Signature:
    """Retain runtime binding and fill only compatible public annotations."""
    return resolve(fn)[0]
