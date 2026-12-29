"""Static, interpreter-local standard library catalog for the explorer."""

import _imp
import ast
import sys
import sysconfig
from functools import lru_cache
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import resolve_name
from pathlib import Path

from . import _stubs, _type_evidence
from ._eligibility import (
    _CHANGED_ARGUMENTS,
    _HEX_CODECS,
    _MULTIBYTE,
    _NETWORK_COMPARISONS,
    _URL_RESULTS,
)


def _entry(name, kind, origin, reason=""):
    return {
        "name": name,
        "kind": kind,
        "origin": str(origin),
        "available": not reason,
        "reason": reason,
    }


def _children(directory):
    """Read one package level without consulting import hooks or sys.path."""
    for path in directory.iterdir():
        if path.is_symlink():
            continue
        if path.is_dir():
            init = path / "__init__.py"
            if init.is_file() and not init.is_symlink():
                yield path.name, "package", init
        elif path.is_file():
            if path.suffix == ".py" and path.stem != "__init__":
                yield path.stem, "source", path
            else:
                for suffix in EXTENSION_SUFFIXES:
                    if path.name.endswith(suffix):
                        yield path.name.removesuffix(suffix), "extension", path
                        break


@lru_cache(maxsize=1)
def _catalog():
    names = sys.stdlib_module_names
    modules = {
        name: _entry(
            name,
            "unavailable",
            "",
            "No matching file or built-in on this interpreter and platform.",
        )
        for name in names
    }
    roots = [
        sysconfig.get_path("stdlib"),
        # In a venv the default platstdlib can point at the venv itself.
        sysconfig.get_path("platstdlib", vars={"platbase": sys.base_exec_prefix}),
        sysconfig.get_config_var("DESTSHARED"),
    ]
    if sys.platform == "win32":
        roots.append(Path(sys.base_prefix) / "DLLs")
    pending = [
        (root, "")
        for root in dict.fromkeys(Path(p) for p in roots if p)
        if root.is_dir()
    ]
    while pending:
        root, prefix = pending.pop()
        try:
            entries = list(_children(root))
        except OSError as exc:
            if prefix:
                modules[prefix[:-1]]["diagnostic"] = str(exc)
            continue
        for leaf, kind, path in entries:
            if not leaf.isidentifier() or (not prefix and leaf not in names):
                continue
            name = prefix + leaf
            modules[name] = _entry(name, kind, path)
            if kind == "package":
                pending.append((path.parent, name + "."))
    for name in modules:
        if name in sys.builtin_module_names:
            modules[name] = _entry(name, "builtin", "built-in")
        elif _imp.is_frozen(name):
            item = _entry(name, "frozen", "frozen")
            if modules[name]["kind"] in {"package", "source"}:
                item["file"] = modules[name]["origin"]
            modules[name] = item
    # CPython 3.14 registers collections.abc in collections/__init__.py
    # instead of shipping abc.py. Follow the same one-hop re-export as
    # earlier versions without importing collections or trusting sys.modules.
    if (
        sys.implementation.name == "cpython"
        and sys.version_info >= (3, 14)
        and "collections.abc" not in modules
        and modules.get("collections", {}).get("kind") == "package"
        and modules.get("_collections_abc", {}).get("available")
    ):
        alias = _entry(
            "collections.abc", "alias", modules["_collections_abc"]["origin"]
        )
        alias["alias_for"] = "_collections_abc"
        modules[alias["name"]] = alias
    return modules


def inventory() -> list[dict]:
    """Include unavailable platform names. Availability means located, not loaded."""
    modules = _catalog()
    return [modules[name].copy() for name in sorted(modules)]


def _text(node):
    # Most parameter annotations and decorators are single names.
    if isinstance(node, ast.Name):
        return node.id
    return ast.unparse(node) if node is not None else ""


def _parameter(arg, kind, default=None):
    return {
        "name": arg.arg,
        "annotation": _text(arg.annotation),
        "kind": kind,
        "required": default is None and not kind.startswith("VAR_"),
        "default": _text(default),
    }


def _signature(fn, receiver, constructor):
    args = fn.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults
    params = [
        _parameter(
            arg,
            "POSITIONAL_ONLY" if arg in args.posonlyargs else "POSITIONAL_OR_KEYWORD",
            default,
        )
        for arg, default in zip(positional, defaults)
    ]
    if receiver and positional:
        params.pop(0)
    if args.vararg:
        params.append(_parameter(args.vararg, "VAR_POSITIONAL"))
    params.extend(
        _parameter(arg, "KEYWORD_ONLY", default)
        for arg, default in zip(args.kwonlyargs, args.kw_defaults)
    )
    if args.kwarg:
        params.append(_parameter(args.kwarg, "VAR_KEYWORD"))
    visible = ast.arguments(
        posonlyargs=args.posonlyargs[receiver:],
        args=args.args[receiver if not args.posonlyargs else 0 :],
        defaults=[d for d in defaults[receiver:] if d is not None],
        vararg=args.vararg,
        kwonlyargs=args.kwonlyargs,
        kw_defaults=args.kw_defaults,
        kwarg=args.kwarg,
    )
    result = constructor or _text(fn.returns)
    return {
        "line": fn.lineno,
        "parameters": params,
        "returns": result,
        "signature": f"({_text(visible)})" + (f" -> {result}" if result else ""),
    }


def _decorated(node, name):
    return any(_text(d).split(".")[-1] == name for d in node.decorator_list)


def _exports(body):
    """Only enforce a complete literal export list. Never evaluate expressions."""
    names = None
    for node in body:
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if not any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
                continue
            value = node.value
            if not isinstance(value, (ast.Tuple, ast.List)) or not all(
                isinstance(n, ast.Constant) and isinstance(n.value, str)
                for n in value.elts
            ):
                return None
            if not isinstance(node, ast.AugAssign):
                names = set()
            if names is not None:
                names.update(n.value for n in value.elts)
        elif (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and _text(node.value.func).startswith("__all__.")
        ):
            return None
    return names


def _symbol(name, kind, source, doc=""):
    return {
        "name": name,
        "kind": kind,
        "source": source,
        "doc": doc,
        "signature": "",
        "parameters": [],
        "overloads": [],
        "returns": "",
        "reason": "",
        "value": "",
    }


def _call(symbol, functions, receiver):
    constructor = symbol["name"] if symbol["kind"] == "class" else ""
    variants = [_signature(fn, receiver, constructor) for fn in functions]
    if not variants:
        symbol["reason"] = "No explicit constructor signature. Use a Python wrapper."
        return

    # Start with a broadly usable form. Keep every alternative selectable,
    # including no-argument calls and byte-oriented signatures.
    def preference(variant):
        fields = variant["parameters"]
        hints = [field["annotation"] for field in fields]
        return (
            sum(hint.startswith(("Callable[", "type[")) for hint in hints),
            sum(hint == "None" or "Literal[" in hint for hint in hints),
            sum("bytes" in hint or "ReadableBuffer" in hint for hint in hints),
            sum("SupportsKeysAndGetItem" in hint for hint in hints),
            sum(field["required"] for field in fields),
            -len(fields),
        )

    selected = min(range(len(variants)), key=lambda i: preference(variants[i]))
    symbol.update(variants[selected])
    if len(variants) > 1:
        symbol["overloads"] = [variant["signature"] for variant in variants]
        symbol["variants"] = variants
        symbol["variant"] = selected
    if isinstance(functions[-1], ast.AsyncFunctionDef):
        symbol["reason"] = "Requires asynchronous execution."


def _declarations(body, source, prefix="", exports=None):
    functions = {}
    symbols = {}
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
            if _decorated(node, "type_check_only"):
                continue
            if isinstance(node, ast.ClassDef):
                if (
                    prefix
                    or name.startswith("_")
                    or exports is not None
                    and name not in exports
                ):
                    continue
                cls = _symbol(name, "class", source, ast.get_docstring(node) or "")
                cls["line"] = node.lineno
                symbols[name] = cls
                members, methods = _declarations(node.body, source, name + ".")
                _call(cls, methods.get("__init__") or methods.get("__new__", []), True)
                symbols.update(members)
            elif not any(
                _text(d).endswith((".setter", ".deleter")) for d in node.decorator_list
            ):
                functions.setdefault(name, []).append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if not isinstance(target, ast.Name) or target.id.startswith("_"):
                    continue
                if exports is not None and target.id not in exports:
                    continue
                name = prefix + target.id
                symbol = _symbol(name, "constant", source)
                symbol["line"] = node.lineno
                symbol["value"] = _text(node.value)[:512]
                symbol["returns"] = _text(getattr(node, "annotation", None))
                symbol["reason"] = "Declared value. Read only."
                symbols[name] = symbol
    for name, variants in functions.items():
        if name.startswith("_") or exports is not None and name not in exports:
            continue
        fn = variants[-1]
        kind = "function"
        if prefix:
            kind = next(
                (
                    d
                    for d in ("classmethod", "staticmethod", "property")
                    if _decorated(fn, d)
                ),
                "method",
            )
        symbol = _symbol(prefix + name, kind, source, ast.get_docstring(fn) or "")
        _call(symbol, variants, kind in {"method", "classmethod", "property"})
        if kind == "property":
            symbol["reason"] = "Instance property. Read only."
        symbols[prefix + name] = symbol
    return symbols, functions


def _imports(tree, item, exports, is_stub, links):
    package = item["name"]
    if item["kind"] != "package":
        package = package.rpartition(".")[0]
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        try:
            target = resolve_name("." * node.level + (node.module or ""), package)
        except ImportError:
            continue
        if target == item["name"] or target not in _catalog():
            continue
        for alias in node.names:
            public = alias.asname or alias.name
            if public.startswith("_"):
                continue
            # Unaliased stub imports are usually annotation dependencies.
            if (
                public == "*"
                or public in (exports or ())
                or (is_stub and alias.asname == alias.name)
            ):
                links.setdefault(target, {})[alias.name] = public


def _reexports(links, exports, symbols, item, use_stubs):
    # One hop only, even for cycles. Restrict resolution to the same inventory.
    for index, (target, aliases) in enumerate(links.items()):
        if index >= 32:
            item["diagnostics"].append("Stopped after 32 re-export targets.")
            break
        origin = _describe(target, use_stubs, follow=False)
        for member in origin["symbols"]:
            base, dot, tail = member["name"].partition(".")
            public = aliases.get(base, base if "*" in aliases else None)
            if not public or exports is not None and public not in exports:
                continue
            name = public + dot + tail
            symbols.setdefault(
                name,
                dict(member, name=name, defined_in=target, original=member["name"]),
            )


def describe(module: str, *, use_stubs: bool = True) -> dict:
    """Read only catalogued files and matching stubs. Do not resolve live objects."""
    return _describe(module, use_stubs, follow=True)


def method(module, key):
    """Resolve a single method with the same evidence as the full catalog."""
    selected = key if module == "builtins" else None
    item = _describe(module, use_stubs=True, follow=True, method=selected)
    return next(
        (s for s in item["symbols"] if s["name"] == key and s["kind"] == "method"),
        None,
    )


def _shape(entry):
    """Compare override calling conventions without evaluating annotations."""
    return entry["kind"], [
        (p["name"], p["kind"], p["required"]) for p in entry["parameters"]
    ]


def _differences(source, stub):
    """Compare simple leaf annotations only. A spelling difference need not be a conflict."""
    scalars = {"int", "float", "bool", "str", "bytes", "None"}
    for a, b in zip(source["parameters"], stub["parameters"]):
        left, right = a["annotation"], b["annotation"]
        if left in scalars and right in scalars and left != right:
            yield a["name"]
    left, right = source["returns"], stub["returns"]
    if left in scalars and right in scalars and left != right:
        yield "return"


def _url_result(node, classes, cls, found):
    """Bind the bundled NamedTuple's AnyStr to its concrete URL result type."""
    if node.name not in _URL_RESULTS or len(node.bases) != 2:
        return
    base, mixin = node.bases
    if not isinstance(base, ast.Subscript):
        return
    parent = classes.get(_text(base.value))
    scalar = _text(base.slice)
    binary = node.name.endswith("Bytes")
    family = node.name.removesuffix("Bytes")
    mixin_name = "_ResultMixin" if family == "DefragResult" else "_NetlocResultMixin"
    if (
        not parent
        or parent.name != f"_{family}Base"
        or parent.lineno >= node.lineno
        or parent.decorator_list
        or parent.keywords
        or [_text(b) for b in parent.bases] != ["NamedTuple", "Generic[AnyStr]"]
        or scalar != ("bytes" if binary else "str")
        or _text(mixin) != mixin_name + ("Bytes" if binary else "Str")
        or not all(
            isinstance(n, ast.FunctionDef) and n.name == "geturl" for n in node.body
        )
    ):
        return
    _record_constructor(parent, cls, base.slice)

    # Only the bundled network-location mixin supplies these read-only
    # properties. Do not generalize this to arbitrary multiple inheritance.
    if family == "DefragResult" or not cls["signature"] or node.name not in found:
        return
    bridge = classes.get(_text(mixin))
    owner = classes.get("_NetlocResultMixinBase")
    if (
        not bridge
        or not owner
        or not owner.lineno < bridge.lineno < node.lineno
        or any(c.decorator_list or c.keywords for c in (bridge, owner))
        or [_text(b) for b in owner.bases] != ["Generic[AnyStr]"]
        or [_text(b) for b in bridge.bases]
        != [
            f"{owner.name}[{scalar}]",
            "_ResultMixinBytes" if binary else "_ResultMixinStr",
        ]
        or [_text(n) for n in bridge.body] != ["__slots__ = ()"]
    ):
        return
    fields = {p["name"] for p in cls["parameters"]}
    for fn in owner.body:
        if (
            not isinstance(fn, ast.FunctionDef)
            or fn.name not in {"hostname", "port"}
            or fn.name in fields
            or [_text(d) for d in fn.decorator_list] != ["property"]
            or _text(fn.args) != "self"
            or _text(fn.returns)
            != ("AnyStr | None" if fn.name == "hostname" else "int | None")
        ):
            continue
        name = f"{node.name}.{fn.name}"
        members, _ = _declarations([fn], "typeshed", node.name + ".")
        symbol = members[name]
        symbol["method_owner"] = owner.name
        if not symbol["doc"]:
            symbol["doc"] = (
                "The host without the port, or None if absent. No DNS lookup is needed."
                if fn.name == "hostname"
                else "The explicit port, or None if absent. Reading an invalid port raises ValueError."
            )
        for key in ("signature", "returns"):
            symbol[key] = symbol[key].replace("AnyStr", scalar)
        found[name] = symbol


def _record_constructor(parent, cls, scalar=None):
    """Only plain, required NamedTuple fields from bundled declarations."""
    fields = []
    names = set()
    for field in parent.body:
        if (
            not isinstance(field, ast.AnnAssign)
            or not isinstance(field.target, ast.Name)
            or field.value is not None
            or field.target.id.startswith("_")
            or field.target.id in names
            or (scalar is not None and _text(field.annotation) != "AnyStr")
        ):
            return
        names.add(field.target.id)
        fields.append(
            ast.arg(arg=field.target.id, annotation=scalar or field.annotation)
        )
    if not fields:
        return
    cls.update(
        constructor=parent.name if parent.name != cls["name"] else "NamedTuple",
        signature=f"({', '.join(map(_text, fields))}) -> {cls['name']}",
        parameters=[_parameter(field, "POSITIONAL_OR_KEYWORD") for field in fields],
        returns=cls["name"],
        reason="",
    )


def _constructors(item, tree, found, provenance):
    """Recover plain source constructors and single inheritance, without imports.

    Empty stubs do not imply a zero-argument runtime constructor. Avoid
    decorated classes, metaclasses and multiple inheritance, whose call
    semantics can differ from those of the first visible base.
    """
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    # A public class may inherit its inputs from an implementation base
    # omitted by __all__. Keep those declarations out of public discovery.
    constructors = dict(found)
    for name, node in classes.items():
        cls = constructors.get(name)
        if cls is None:
            cls = constructors[name] = _symbol(name, "class", provenance)
            # Resolve hidden constructors separately from public methods.
            methods = [
                n
                for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name in {"__init__", "__new__"}
                and not _decorated(n, "type_check_only")
            ]
            _call(cls, [n for n in methods if n.name == "__init__"] or methods, True)
        # HTTP enums construct their members at class definition time. Calling
        # the finished enum looks up a value, never a new phrase or description.
        if (
            item["name"] == "http"
            and item["origin"] == _catalog().get("http", {}).get("origin")
            and provenance == "source"
            and name in {"HTTPMethod", "HTTPStatus"}
            and [_text(d) for d in node.decorator_list]
            == [f"_simple_enum({'IntEnum' if name == 'HTTPStatus' else 'StrEnum'})"]
            and cls["parameters"]
            and cls["parameters"][0]["name"] == "value"
        ):
            cls.update(
                parameters=cls["parameters"][:1],
                signature=f"(value) -> {name}",
                constructor="enum lookup",
            )
        if cls["kind"] != "class" or cls["signature"]:
            continue
        if provenance == "typeshed" and name in found and not node.keywords:
            bases = [_text(base) for base in node.bases]
            if bases == ["NamedTuple"] and not node.decorator_list:
                _record_constructor(node, cls)
                continue
            # TokenInfo adds only exact_type to a private typing-only tuple.
            # Do not infer arbitrary subclasses (some replace __new__).
            if (
                item["name"] == "tokenize"
                and name == "TokenInfo"
                and bases == ["_TokenInfo"]
                and [_text(d) for d in node.decorator_list] in ([], ["disjoint_base"])
                and len(node.body) == 1
                and isinstance(node.body[0], ast.FunctionDef)
                and node.body[0].name == "exact_type"
                and _decorated(node.body[0], "property")
                and (parent := classes.get("_TokenInfo"))
                and parent.lineno < node.lineno
                and not parent.keywords
                and [_text(d) for d in parent.decorator_list] == ["type_check_only"]
                and [_text(base) for base in parent.bases] == ["NamedTuple"]
            ):
                _record_constructor(parent, cls)
                continue
        if node.decorator_list or node.keywords:
            continue
        if len(node.bases) > 1:
            if provenance == "typeshed" and item["name"] == "urllib.parse":
                _url_result(node, classes, cls, found)
            continue
        if any(
            isinstance(n, ast.Assign | ast.AnnAssign)
            and any(
                isinstance(t, ast.Name) and t.id in {"__init__", "__new__"}
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
            )
            for n in node.body
        ):
            continue
        base = node.bases[0] if node.bases else None
        if isinstance(base, ast.Subscript):
            base = base.value
        parent = _text(base) if base else "object"
        if parent == "object" and provenance == "source":
            cls.update(
                signature=f"() -> {name}", returns=name, reason="", constructor="object"
            )
        elif parent in classes and classes[parent].lineno < node.lineno:
            inherited = constructors.get(parent)
            if (
                not inherited
                or inherited["kind"] != "class"
                or not inherited["signature"]
            ):
                continue
            cls.update(
                parameters=[dict(p) for p in inherited["parameters"]],
                signature=inherited["signature"].rsplit(" -> ", 1)[0] + " -> " + name,
                returns=name,
                reason="",
                constructor=inherited.get("constructor", parent),
            )
            if inherited.get("variants"):
                cls["variants"] = [
                    dict(
                        v,
                        signature=v["signature"].rsplit(" -> ", 1)[0] + " -> " + name,
                        returns=name,
                        parameters=[dict(p) for p in v["parameters"]],
                    )
                    for v in inherited["variants"]
                ]
                cls["overloads"] = [v["signature"] for v in cls["variants"]]
                cls["variant"] = inherited["variant"]
        elif (
            provenance == "source"
            and parent == "codecs.Codec"
            and item["name"].startswith("encodings.")
        ):
            # The stdlib's stateless codec base inherits object construction.
            # Stateful encoders and decoders have different signatures.
            cls.update(
                signature=f"() -> {name}", returns=name, reason="", constructor=parent
            )


def _inherited_methods(tree, found, source, existing):
    """Collect public methods along unambiguous local base chains."""
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}

    def plain(cls):
        return not cls.keywords and all(
            source == "typeshed" and _text(d) in {"disjoint_base", "final"}
            for d in cls.decorator_list
        )

    members = {}
    remaining = 2048
    for name, cls in classes.items():
        if name not in found or found[name]["kind"] != "class":
            continue
        hidden = set()
        for _ in range(16):
            if not plain(cls):
                break
            body = cls.body
            if len(cls.bases) == 1:
                base = cls.bases[0]
            elif (
                source == "typeshed"
                and len(cls.bases) == 2
                and isinstance(cls.bases[0], ast.Name)
                and (mixin := classes.get(cls.bases[0].id))
                and mixin.lineno < cls.lineno
                and plain(mixin)
                and not mixin.bases
                and isinstance(cls.bases[1], ast.Subscript)
            ):
                # A parentless mixin before a local generic base, as in
                # IPv4Network. Its names shadow the second base. Preserve
                # concrete overrides omitted by the stub (IPv6Network.hosts).
                body = [*body, *mixin.body]
                hidden.update(
                    n.partition(".")[2] for n in existing if n.startswith(name + ".")
                )
                base = cls.bases[1].value
            else:
                break
            if not isinstance(base, ast.Name) or base.id not in classes:
                break
            parent = classes[base.id]
            if parent.lineno >= cls.lineno or not plain(parent):
                break
            # A conditional definition or assignment may shadow a method even
            # when not represented by a public declaration in this catalog.
            for node in body:
                if isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    hidden.add(node.name)
                    continue
                for child in ast.walk(node):
                    if isinstance(child, ast.Name) and isinstance(
                        child.ctx, (ast.Store, ast.Del)
                    ):
                        hidden.add(child.id)
                    elif isinstance(
                        child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    ):
                        hidden.add(child.name)
                    elif isinstance(child, ast.alias):
                        hidden.add(child.asname or child.name.partition(".")[0])
            cls = parent
            if cls not in members:
                methods = [
                    fn
                    for fn in cls.body
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                members[cls] = _declarations(methods, source, cls.name + ".")[0]
            for key, method in members[cls].items():
                tail = key.partition(".")[2]
                if tail in hidden:
                    continue
                public = name + "." + tail
                found[public] = dict(
                    method,
                    name=public,
                    method_owner=cls.name,
                    parameters=[dict(p) for p in method["parameters"]],
                )
                if "variants" in method:
                    found[public]["variants"] = [
                        dict(v, parameters=[dict(p) for p in v["parameters"]])
                        for v in method["variants"]
                    ]
                remaining -= 1
                if not remaining:
                    return


# Typeshed describes concrete CPython methods through mutable collection
# protocols. UserDict and ChainMap actually inherit the Python mixins.
_COLLECTION_BASES = {
    "builtins": {
        "list": ("MutableSequence", "reverse"),
        "bytearray": ("MutableSequence", "reverse"),
        "set": ("MutableSet", "pop"),
        "dict": ("MutableMapping", "popitem setdefault update"),
    },
    "array": {"array": ("MutableSequence", "reverse")},
    "collections": {
        "deque": ("MutableSequence", "reverse"),
        "UserDict": ("MutableMapping", "pop popitem setdefault update"),
        "ChainMap": ("MutableMapping", "update"),
    },
}


@lru_cache(maxsize=1)
def _collection_bases():
    tree = _stubs.parse_stub(_stubs._TYPESHED / "typing.pyi")
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name in {"MutableMapping", "MutableSequence", "MutableSet"}
    }


def _collection_methods(module, tree, symbols):
    """Use only exact direct bases from bundled stubs, preserving local overrides."""
    for cls in tree.body:
        if (
            not isinstance(cls, ast.ClassDef)
            or cls.name not in _COLLECTION_BASES[module]
        ):
            continue
        base, names = _COLLECTION_BASES[module][cls.name]
        if (
            len(cls.bases) != 1
            or not isinstance(cls.bases[0], ast.Subscript)
            or _text(cls.bases[0].value) != base
            or not (parent := _collection_bases().get(base))
        ):
            continue
        methods = [
            fn
            for fn in parent.body
            if isinstance(fn, ast.FunctionDef) and fn.name in names.split()
        ]
        members, _ = _declarations(methods, "typeshed", cls.name + ".")
        for name, member in members.items():
            if module == "collections" and cls.name in {"UserDict", "ChainMap"}:
                member["method_owner"] = base
                # A kwargs-only update loses its entire payload when a
                # wrapper omits **kwargs. Start with explicit key-value pairs.
                if name.endswith(".update"):
                    for index, variant in enumerate(member.get("variants", ())):
                        params = variant["parameters"]
                        if len(params) == 1 and params[0]["annotation"].startswith(
                            "Iterable[tuple["
                        ):
                            member.update(variant, variant=index)
                            break
            symbols.setdefault(name, dict(member, declaration_module="typing"))


@lru_cache(maxsize=1)
def _codec_contract():
    # The base contract includes both the converted value and consumed length.
    # The private _MultibyteCodec stub incorrectly omits the latter.
    tree = _stubs.parse_stub(_stubs._TYPESHED / "codecs.pyi")
    return _declarations(tree.body, "typeshed", exports={"Codec"})[0]


def _bound_codec(module, symbols):
    """Recognize only the fixed binding in the interpreter's codec source."""
    provider = _MULTIBYTE[module]
    encoding = module.split(".")[1]
    if (
        not _catalog().get(provider, {}).get("available")
        or symbols.get("Codec", {}).get("constructor") != "codecs.Codec"
        or symbols.get("codec", {}).get("value") != f"{provider}.getcodec({encoding!r})"
    ):
        return
    for method in ("encode", "decode"):
        name = f"Codec.{method}"
        binding = symbols.get(name, {})
        if binding.get("value") != f"codec.{method}":
            continue
        contract = _codec_contract().get(name)
        if not contract or contract["kind"] != "method":
            continue
        symbols[name] = dict(
            contract,
            parameters=[dict(p) for p in contract["parameters"]],
            declaration_module="codecs",
            value=binding["value"],
            doc=f"Return the {encoding} conversion and input length consumed.",
        )


def _merge(item, symbols, tree, provenance, exports, *, owner=None):
    # Keep the complete tree for aliases and inherited methods. For the bundled
    # builtins stub we only need the declaring class, never its constructor.
    if owner:
        exports = {owner}
    found, _ = _declarations(tree.body, provenance, exports=exports)
    if not owner:
        _constructors(item, tree, found, provenance)
    if provenance in {"source", "typeshed"}:
        _inherited_methods(tree, found, provenance, symbols)
    for name, symbol in found.items():
        previous = symbols.get(name)
        if previous:
            symbol["doc"] = previous["doc"] or symbol["doc"]
            symbol["value"] = previous["value"] or symbol["value"]
            if previous["signature"] and not symbol["signature"]:
                continue
            if (
                previous["signature"]
                and provenance != "typeshed"
                and _shape(previous) != _shape(symbol)
            ):
                item["diagnostics"].append(
                    f"{name}: ignored {provenance} signature that differs from source."
                )
                continue
            if previous.get("method_owner") and provenance != "typeshed":
                symbol["method_owner"] = previous["method_owner"]
            if previous["signature"] and provenance != "typeshed":
                if symbol["overloads"]:
                    for number, variant in enumerate(symbol["variants"], 1):
                        if _shape(previous) != _shape(
                            dict(variant, kind=symbol["kind"])
                        ):
                            item["diagnostics"].append(
                                f"{name}: {provenance} overload {number} has a different "
                                "call shape. Check the implementation before use."
                            )
                elif not previous["overloads"]:
                    differences = list(_differences(previous, symbol))
                    if differences:
                        item["diagnostics"].append(
                            f"{name}: {provenance} annotations differ from source for "
                            f"{', '.join(differences)}. Showing the static stub."
                        )
        symbols[name] = symbol


_INPUT_HELP = {
    "inspect": {
        name: 'Enter argument names as a JSON array, e.g. ["price"]. For variadic names enter a quoted string or null.'
        for name in ("Arguments", "ArgInfo", "FullArgSpec")
    },
    "tokenize": {
        name: "Enter start and end as [row, column]. For x**2 use the number for token.OP, string **, start [1, 1] and end [1, 3]."
        for name in ("TokenInfo", "TokenInfo.exact_type")
    },
    "decimal": {
        "DecimalTuple": "Enter sign 0 or 1, digits as a JSON array and an exponent. For -12.50 use 1, [1,2,5,0] and -2. Special exponents are n, N or F."
    },
    "datetime": {
        "date.today": "For a fixed day, use date.fromisoformat with date_string set to 2024-02-29.",
        **{
            name: "For a fixed instant, use datetime.fromisoformat with date_string set to 2024-02-29T12:30+05:30."
            for name in ("datetime.now", "datetime.today", "datetime.utcnow")
        },
        **{
            name: "For UTC calendar fields, use time.gmtime with seconds set to 0. This does not convert to local time."
            for name in ("date.fromtimestamp", "datetime.fromtimestamp")
        },
        "datetime.timestamp": "For UTC fields only, use calendar.timegm with tuple set to [1970,1,1,0,0,0]. Convert to UTC first.",
        "datetime.strptime": "For ISO text, use datetime.fromisoformat with date_string set to 2024-02-29T12:30+05:30.",
        **{
            f"{owner}.strftime": f"For ISO text, use {owner}.isoformat with new.year, new.month and new.day. It takes no format string."
            for owner in ("date", "datetime")
        },
        "time.strftime": "For ISO text, use time.isoformat with new.hour set to 12. It takes no format string.",
    },
    "time": {
        "localtime": "For UTC instead of local time, use time.gmtime with an explicit seconds value such as 0.",
        "mktime": "For UTC instead of local time, use calendar.timegm with tuple set to [1970,1,1,0,0,0].",
    },
    "operator": {
        "itemgetter": "This builds a callable. To read one key or index, use operator.getitem with a JSON object or array.",
        "attrgetter": "Attribute lookup can run Python code. For a JSON field, use operator.getitem with its key.",
        "methodcaller": "This builds a callable. Select a reviewed method directly and supply its constructor fields.",
        "call": "Choose the target function directly. Text cannot supply executable Python.",
    },
    "functools": {
        "partial": "Select the original function and fill its arguments. Saving a callable with bound arguments requires a Python wrapper."
    },
    "collections": {
        "Counter.fromkeys": "Counter does not implement fromkeys. To count occurrences, pass the items to collections.Counter. For a shared default, use dict.fromkeys.",
        "ChainMap.clear": "To see the remaining mappings without the first one, select ChainMap.parents.",
        **{
            name: 'For the pair overload, enter m as a JSON array such as [["tea", 3], ["coffee", 5]].'
            for name in ("UserDict.update", "ChainMap.update")
        },
    },
    "urllib.parse": {
        owner
        + ".geturl": "Assemble supplied URL parts locally. Enter empty text for unused parts."
        + (
            " Use ASCII or percent-encoded text for bytes."
            if owner.endswith("Bytes")
            else ""
        )
        for owner in _URL_RESULTS
    },
    "itertools": {
        "starmap": "Apply the selected function to each JSON pair, e.g. [[2, 3], [4, 5]].",
        "takewhile": "Keep the initial items that satisfy the predicate. Stop at the first false result.",
    },
    "difflib": {
        "diff_bytes": 'Enter a and b as JSON arrays of hexadecimal lines, up to 1024 bytes each, e.g. ["410a", "ff0a"]. Use UTF-8 text for labels and line endings.',
    },
    "builtins": {
        name: "Paste the 256-byte hex result of bytes.maketrans, or null for deletion only."
        for name in ("bytes.translate", "bytearray.translate")
    },
    "email.utils": {
        "format_datetime": "Enter an ISO datetime such as 2024-02-29T12:30+05:30."
    },
    **{
        module: {"Codec.decode": "Enter up to 1024 hexadecimal bytes, e.g. 41."}
        for module in _HEX_CODECS
    },
    "ipaddress": {
        f"{owner}.{operation}": "Enter an aligned CIDR network of the same IP version for other."
        for owner in ("IPv4Network", "IPv6Network")
        for operation in _NETWORK_COMPARISONS.split()
    },
    "gzip": {
        "compress": "Supply mtime in seconds, or 0 for reproducible output.",
        "decompress": "Paste up to 1024 gzip bytes in hexadecimal.",
    },
    "pickle": {"decode_long": "Enter up to 1024 hexadecimal bytes, e.g. 00 ff."},
}


for (_module, _name), _arg in _CHANGED_ARGUMENTS.items():
    _guide = {
        "heapq": "Enter a JSON array. For push, pop or replace, start with a heap.",
        "bisect": "Enter a sorted JSON array. Use the same key for sorting and insertion.",
        "operator": "Enter a JSON array and index or a JSON object and key.",
    }[_module]
    _INPUT_HELP.setdefault(_module, {})[_name] = (
        f"{_guide} Preview return_value and the updated {_arg}. No changes are saved."
    )


def _finish(item, symbols, exports):
    for name in exports or ():
        if name not in symbols and name.isidentifier() and not name.startswith("_"):
            symbol = _symbol(name, "unknown", "export")
            symbol["reason"] = "Re-export or dynamic value without a local declaration."
            symbols[name] = symbol
    item["symbols"] = sorted(symbols.values(), key=lambda s: s["name"])
    if not symbols:
        item["reason"] = "No static public declarations found in source or stubs."
    return item


def _describe(module, use_stubs, follow, *, method=None):
    if module not in _catalog():
        raise ValueError(f"Unknown standard library module: {module}")
    item = dict(_catalog()[module], doc="", symbols=[], diagnostics=[])
    if diagnostic := item.get("diagnostic"):
        item["diagnostics"].append(diagnostic)
    if not item["available"]:
        return item
    path = item.get("file", item["origin"])
    source = Path(path) if path.endswith(".py") and item["kind"] != "alias" else None
    symbols = {}
    exports = None
    links = {}
    if follow and "alias_for" in item:
        links[item["alias_for"]] = {"*": "*"}
    scopes = {}
    for is_stub in (False, True):
        if is_stub and not use_stubs:
            continue
        try:
            if is_stub:
                stub = _stubs.find_stub(module, source)
                if stub is None:
                    continue
                if stub.stat().st_size > 4 * 1024 * 1024:
                    raise ValueError("Stub exceeds the 4 MiB static inspection limit.")
                tree = _stubs.parse_stub(stub)
                provenance = _stubs.provenance(stub)
            elif source:
                if source.stat().st_size > 4 * 1024 * 1024:
                    raise ValueError(
                        "Source exceeds the 4 MiB static inspection limit."
                    )
                tree = _stubs.active_source(
                    ast.parse(source.read_bytes(), filename=str(source))
                )
                provenance = "source"
            else:
                continue
            item["doc"] = item["doc"] or ast.get_docstring(tree) or ""
            if exports is None:
                exports = _exports(tree.body)
            if follow:
                _imports(tree, item, exports, is_stub, links)
            scopes[module, provenance] = _type_evidence.Scope(
                tree, module, item["kind"] == "package", provenance
            )
            if provenance == "typeshed" and module in _MULTIBYTE:
                _bound_codec(module, symbols)
            # Overrides and re-exports still take the full catalog path.
            if provenance != "typeshed" or exports is not None or links:
                method = None
            owner = method.partition(".")[0] if method else None
            _merge(item, symbols, tree, provenance, exports, owner=owner)
            if provenance == "typeshed" and module in _COLLECTION_BASES:
                _collection_methods(module, tree, symbols)
        except (SyntaxError, ValueError, OSError, RecursionError) as exc:
            item["diagnostics"].append(str(exc))
    _reexports(links, exports, symbols, item, use_stubs)
    for name, hint in _INPUT_HELP.get(item["name"], {}).items():
        if symbols.get(name, {}).get("signature"):
            symbol = symbols[name]
            # A hint would otherwise suppress the explorer's offline reference.
            if not symbol["doc"]:
                from ._stdlib_docs import DOCS

                if doc := DOCS.get((module, name)):
                    symbol.update(doc=doc, doc_source="CPython 3.12")
            symbol["doc"] = (hint + "\n\n" + symbol["doc"]).strip()
    _finish(item, symbols, exports)
    if method:
        item["symbols"] = [symbols[method]] if method in symbols else []
    _type_evidence.enrich(item, scopes)
    return item
