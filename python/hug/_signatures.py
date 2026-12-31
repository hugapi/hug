"""Trusted runtime inspection only. Static tools never call these helpers."""

import ast
import inspect
import operator
import sys
import typing
from enum import EnumType
from functools import partial, reduce
from pathlib import Path
from types import MethodDescriptorType, ModuleType, UnionType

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


def forward_signature(fn) -> inspect.Signature:
    """Inspect runtime annotations while tolerating unresolved forward references."""
    if sys.version_info >= (3, 14):
        return inspect.signature(fn, annotation_format=Format.FORWARDREF)
    return inspect.signature(fn)


class _MissingAnnotation(NameError):
    """A public annotation was a single unresolved name."""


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


def _description(value):
    """Only legacy prose that cannot be a Python expression is CLI help."""
    if len(value) > 256 or not value.isprintable():
        return False
    words = value.split()
    if len(words) < 2 or not all(word.isalpha() for word in words):
        return False
    try:
        ast.parse(value, mode="eval")
    except SyntaxError:
        return True
    return False


def _runtime_signature(fn, *, command_help=False) -> inspect.Signature:
    """Keep private parameters for binding while ignoring their annotations."""
    # Preserve actual types (including local aliases) when available.
    # Unresolved private names may become ForwardRefs, which we discard.
    sig = forward_signature(fn)

    replacements = {}
    strings = {}
    for name, param in sig.parameters.items():
        if name.startswith("_"):
            replacements[name] = inspect.Parameter.empty
        elif isinstance(param.annotation, str):
            if _description(param.annotation):
                if not command_help:
                    raise ValueError(
                        f"{name}: use Annotated[str, hug.Argument(help=...)] for command help."
                    )
                from ._commands import Argument

                replacements[name] = typing.Annotated[
                    str, Argument(help=param.annotation)
                ]
            else:
                strings[name] = param.annotation
    if isinstance(sig.return_annotation, str):
        strings["return"] = sig.return_annotation
    if strings:
        try:
            replacements.update(_public_strings(fn, strings))
        except NameError as exc:
            # Do not access deferred annotations again for a diagnostic.
            for field, hint in strings.items():
                if type(hint) is str and hint.isidentifier() and hint == exc.name:
                    raise _MissingAnnotation(
                        f"{field}: unresolved annotation. Import the type or declare a supported type.",
                        name=exc.name,
                    ) from exc
            raise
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


# Stub expressions can only construct types from the vocabulary below.
# A small vocabulary gives adapters concrete Python data types. All other
# expressions stay visible in the original declarations.
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

_SCALARS = {
    t.__name__: t
    for t in (
        str,
        bool,
        int,
        float,
        complex,
        bytes,
        UUID,
        Decimal,
        Path,
        datetime,
        date,
        time,
    )
}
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


def _annotation(expression, aliases, records):
    # Only exact named records can use a live class. Do not apply operators
    # or subscriptions to user-defined classes while reading stub expressions.
    if isinstance(expression, ast.Name) and expression.id in records:
        return records[expression.id]
    budget = 256

    def qualified(node):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            module = aliases.get(node.value.id, node.value)
            if isinstance(module, ast.Name) and module.id in (
                "typing",
                "typing_extensions",
                "builtins",
                "uuid",
                "decimal",
                "pathlib",
                "datetime",
            ):
                return node.attr
        return None

    def convert(node, seen=frozenset()):
        # Even a short chain of pair aliases can expand exponentially.
        nonlocal budget
        budget -= 1
        if budget < 0:
            raise ValueError
        if node is None:
            return _EMPTY
        if isinstance(node, ast.Constant):
            if node.value is None:
                return type(None)
            if isinstance(node.value, str):
                return convert(ast.parse(node.value, mode="eval").body, seen)
        if isinstance(node, ast.Name):
            name = node.id
            if name in seen:
                raise ValueError
            if name in aliases:
                return convert(aliases[name], seen | {name})
            if name in _SCALARS:
                return _SCALARS[name]
            if name in _CONTAINERS:
                return _CONTAINERS[name]
            if name == "SupportsIndex":
                return int
            if name == "SupportsFloat":
                return float
        if member := qualified(node):
            return convert(ast.Name(id=member, ctx=ast.Load()), seen)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            left = convert(node.left, seen)
            right = convert(node.right, seen)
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
            name = qualified(base) or ast.unparse(base)
            items = (
                node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            )
            if name == "Literal":
                values = tuple(ast.literal_eval(i) for i in items)
                if values and all(
                    type(v) in (int, str, bool, bytes, type(None)) for v in values
                ):
                    return typing.Literal[values]
            elif name == "Annotated" and len(items) > 1:
                metadata = tuple(ast.literal_eval(i) for i in items[1:])
                if all(
                    type(v) in (int, str, float, bool, bytes, type(None))
                    for v in metadata
                ):
                    return typing.Annotated[convert(items[0], seen), *metadata]
            elif name == "Optional" and len(items) == 1:
                return convert(items[0], seen) | None
            elif name == "Union":
                return reduce(operator.or_, (convert(i, seen) for i in items))
            elif name in _CONTAINERS:
                container = _CONTAINERS[name]
                if (
                    container is tuple
                    and len(items) == 2
                    and isinstance(items[1], ast.Constant)
                    and items[1].value is ...
                ):
                    return tuple[convert(items[0], seen), ...]
                if container is tuple or len(items) == (2 if container is dict else 1):
                    return container[tuple(convert(i, seen) for i in items)]
        raise ValueError

    return convert(expression)


def _compatible_default(annotation, default):
    """Check only scalar and single nullable scalar hints. Keep Python defaults."""
    if typing.get_origin(annotation) in (UnionType, typing.Union):
        members = typing.get_args(annotation)
        if len(members) == 2 and type(None) in members:
            if default is None:
                return True
            annotation = next(member for member in members if member is not type(None))
    return (
        annotation not in (str, int, float, bool, bytes)
        or type(default) is annotation
        or (annotation is float and type(default) is int)
    )


def _records(tree, module):
    """Recognize matching declarations already present in a trusted module."""
    records = {}
    for item in tree.body:
        if isinstance(item, ast.ClassDef):
            cls = vars(module).get(item.name)
            if (
                type(cls) is EnumType
                or typing.is_typeddict(cls)
                or (type(cls) is type and "__dataclass_fields__" in vars(cls))
            ):
                records[item.name] = cls
    return records


def _matches(node, sig, bound, constructor):
    from ._stubs import parameters

    fields = list(parameters(node))
    if bound:
        if not fields or fields[0][1] not in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            return None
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


def _constructor_name(cls, tree):
    """Walk only plain, same-module bases confirmed by both Python and the stub."""
    from . import _stubs

    name = cls.__qualname__
    while True:
        for method in ("__init__", "__new__"):
            candidate = f"{name}.{method}"
            if _stubs.overloads(tree, candidate):
                return candidate
        if (
            type(cls) is not type
            or len(cls.__bases__) != 1
            or "__init__" in vars(cls)
            or "__new__" in vars(cls)
        ):
            break
        base = cls.__bases__[0]
        if type(base) is not type or base.__module__ != cls.__module__:
            break
        owners = [
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == name
        ]
        if (
            len(owners) != 1
            or owners[0].keywords
            or owners[0].decorator_list
            or len(owners[0].bases) != 1
            or not isinstance(owners[0].bases[0], ast.Name)
            or owners[0].bases[0].id != base.__qualname__
        ):
            break
        cls, name = base, base.__qualname__
    return name + ".__init__"


def _compiled_owner(fn):
    """Recover the declaring type for C methods with no __module__."""
    if type(fn) is MethodDescriptorType:
        return fn.__objclass__, False
    if inspect.isbuiltin(fn) and not isinstance(fn.__self__, ModuleType):
        receiver = fn.__self__
        cls = receiver if inspect.isclass(receiver) else type(receiver)
        descriptor = inspect.getattr_static(cls, fn.__name__, None)
        if type(descriptor) is MethodDescriptorType:
            return descriptor.__objclass__, True
    return None, False


def _standard_module(module):
    from . import _stubs

    if origin := vars(module).get("__file__"):
        return _stubs._stdlib(Path(origin))
    # A built-in can use a different import name (math.integer is _math_integer).
    return getattr(module.__spec__, "name", module.__name__) in sys.builtin_module_names


def _merge(fn, sig, info):
    from . import _stubs

    module = getattr(fn, "__module__", None)
    name = getattr(fn, "__qualname__", None)
    bound_method = False
    if not module and name:
        owner, bound_method = _compiled_owner(fn)
        if owner is not None and name == f"{owner.__qualname__}.{fn.__name__}":
            module = owner.__module__
    if (
        not module
        or not name
        or "<" in name
        or getattr(fn, "__signature__", None) is not None
    ):
        return sig
    live = sys.modules.get(module)
    file = getattr(live, "__file__", None)
    source = Path(file) if file else None
    if (
        not source
        and inspect.isfunction(fn)
        and not fn.__code__.co_filename.startswith("<")
    ):
        source = Path(fn.__code__.co_filename)
    if source and module in ("_hug_target", "__main__") and source.stem.isidentifier():
        module = source.stem
    path = _stubs.find_stub(module, source)
    # CPython 3.15 moved integer operations into math.integer. Older
    # typeshed snapshots declare them at their public math re-export.
    if not path and module == "math.integer" and inspect.isbuiltin(fn):
        parent = sys.modules.get("math")
        if (
            fn.__self__ is live
            and isinstance(live, ModuleType)
            and isinstance(parent, ModuleType)
            and vars(parent).get(name) is fn
            and _standard_module(live)
            and _standard_module(parent)
        ):
            origin = vars(parent).get("__file__")
            path = _stubs.find_stub("math", Path(origin) if origin else None)
    if not path:
        return sig
    info["source"] = _stubs.provenance(path)
    tree = _stubs.parse_stub(path)
    constructor = inspect.isclass(fn)
    if constructor:
        name = _constructor_name(fn, tree)
    declarations = _stubs.overloads(tree, name)
    diagnostics = info["diagnostics"]
    if not declarations:
        diagnostics.append(f"No declaration for {name} in the selected stub.")
        return sig
    info["overloads"] = _stubs.alternatives(tree, name)
    bound = constructor or bound_method or inspect.ismethod(fn)
    matches = [_matches(node, sig, bound, constructor) for node in declarations]
    if None in matches:
        info["unresolved_inputs"] = list(sig.parameters)
        diagnostics.append(
            "Stub parameter names, kinds or required inputs differ. Kept the runtime signature."
        )
        return sig
    aliases = _stubs.aliases(tree)
    records = _records(tree, live) if live else {}
    updates = {}
    for key in matches[0]:
        try:
            values = [_annotation(m[key], aliases, records) for m in matches]
        except (ValueError, SyntaxError, TypeError, RecursionError, OverflowError):
            info.setdefault("unresolved_inputs", []).append(key)
            diagnostics.append(
                f"{key} has an unsupported stub type. See the original declaration."
            )
            continue
        annotation = values[0]
        if any(value != annotation for value in values):
            info.setdefault("unresolved_inputs", []).append(key)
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
            if key != "return":
                default = sig.parameters[key].default
                if default is not _EMPTY and not _compatible_default(
                    annotation, default
                ):
                    diagnostics.append(
                        f"{key} has a default incompatible with the stub. Kept the runtime default."
                    )
                    continue
            updates[key] = annotation
            info["annotations"][key] = info["source"]
    return sig.replace(
        parameters=[
            p.replace(annotation=updates[p.name]) if p.name in updates else p
            for p in sig.parameters.values()
        ],
        return_annotation=updates.get("return", sig.return_annotation),
    )


def resolve(fn, *, command_help=False) -> tuple[inspect.Signature, dict]:
    """Trusted inspection with per-field origins and inert stub alternatives."""
    sig = _runtime_signature(fn, command_help=command_help)
    origin = "runtime" if getattr(fn, "__signature__", None) is not None else "inline"
    annotations = {
        p.name: origin for p in sig.parameters.values() if p.annotation is not _EMPTY
    }
    if sig.return_annotation is not _EMPTY:
        annotations["return"] = origin
    info = {
        "source": "runtime",
        "annotations": annotations,
        "overloads": [],
        "diagnostics": [],
    }
    try:
        sig = _merge(fn, sig, info)
    except (OSError, SyntaxError, ValueError, RecursionError, OverflowError):
        info["unresolved_inputs"] = list(sig.parameters)
        info["diagnostics"].append(
            "Could not read the stub. Check its syntax and file permissions."
        )
    info["suggestions"] = {
        p.name: type(p.default).__name__
        for p in sig.parameters.values()
        if not p.name.startswith("_")
        and p.annotation is _EMPTY
        and type(p.default) in (str, bool, int, float)
    }
    return sig, info


def require_shared_args(fn, sig):
    """A second interface must not silently lose HTTP-only validation or projection."""
    for name, hint in getattr(fn, "__hug_http_args__", {}).items():
        if name == "return":
            declared = sig.return_annotation
        else:
            param = sig.parameters.get(name)
            declared = param.annotation if param else sig.empty
        if declared is not hint:
            raise ValueError(
                f"{fn.__name__}: declare the args= converter or projection for {name} on the function or use separate wrappers."
            )


def operation_signature(sig, entry):
    """Apply HTTP converters to this registration only, after resolving the Python signature."""
    hints = getattr(entry, "args", None)
    if getattr(entry, "version", None) is not None or getattr(
        entry, "unversioned_only", False
    ):
        from .directives import api_version

        # Resolve before compiling the operation so clients and descriptions
        # never advertise a version directive as a caller-supplied field.
        params = dict(sig.parameters)
        for name in ("api_version", "hug_api_version"):
            param = params.get(name)
            if (
                param is not None
                and param.annotation is sig.empty
                and name not in (hints or {})
                and name not in entry.inputs
                and "{" + name + "}" not in entry.name.split("/")
                and param.kind in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY)
            ):
                params[name] = param.replace(annotation=api_version)
        sig = sig.replace(parameters=params.values())
    if not hints:
        return sig
    from ._marshmallow import is_schema

    params = dict(sig.parameters)
    result = sig.return_annotation
    for key, hint in hints.items():
        if hint is sig.empty or isinstance(hint, str):
            raise ValueError(f"{key}: supply an actual type or converter in args=.")
        if key == "return":
            if not (
                result is sig.empty
                or result is hint
                or result is dict
                and is_schema(hint)
            ):
                raise ValueError(
                    "return: keep the declared projection or use a separate HTTP wrapper."
                )
            result = hint
            continue
        if key not in params:
            raise ValueError(f"{key}: unknown HTTP args= parameter.")
        param = params[key]
        old = param.annotation
        if (
            key in entry.provide
            or _sensitive(key)
            or key in ("request", "response", "hug_timer")
            or getattr(old, "directive", False)
            or getattr(hint, "directive", False)
        ):
            raise ValueError(
                f"{key}: keep providers, credentials and directives out of args=."
            )
        if old is not hint and all(
            old is not kind for kind in (sig.empty, int, float, bool, str)
        ):
            raise ValueError(
                f"{key}: keep the declared converter or constraint. Use a separate HTTP wrapper."
            )
        params[key] = param.replace(annotation=hint)
    return sig.replace(parameters=params.values(), return_annotation=result)


class UnresolvedInput(inspect.Parameter):
    """Keep rejected stub evidence through binding without changing Python types."""


def signature(fn, entry=None) -> inspect.Signature:
    """Retain runtime binding and fill only compatible public annotations."""
    sig, info = resolve(
        fn, command_help=getattr(entry, "command_version", None) is not None
    )
    from ._local import raw

    target = raw(fn)
    if getattr(target, "__hug_inject__", None):
        from ._composition import Plan

        sig = Plan(target, sig).signature
    if unresolved := info.get("unresolved_inputs"):
        sig = sig.replace(
            parameters=[
                UnresolvedInput(p.name, p.kind)
                if p.name in unresolved
                and p.annotation is _EMPTY
                and p.default is _EMPTY
                else p
                for p in sig.parameters.values()
            ]
        )
    return operation_signature(sig, entry)
