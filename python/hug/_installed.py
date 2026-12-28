"""Describe an explicitly selected installed library without importing it."""

import ast
import hashlib
import sys
import sysconfig
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import resolve_name
from pathlib import Path

from . import _stdlib, _stubs, _type_evidence
from ._signatures import _hide_default, _sensitive


def _roots():
    return tuple(
        dict.fromkeys(
            Path(sysconfig.get_path(k)).resolve() for k in ("purelib", "platlib")
        )
    )


def _public(name):
    return name.isascii() and name.isidentifier() and not name.startswith("_")


def _validate(target):
    parts = target.split(".")
    if (
        len(target) > 1024
        or len(parts) > 32
        or not all(map(_public, parts))
        or parts[0] in sys.stdlib_module_names
    ):
        raise ValueError("Choose a public installed module or function.")
    local = Path(parts[0])
    if local.is_dir() or any(
        local.with_suffix(s).exists() for s in (".py", *EXTENSION_SUFFIXES)
    ):
        raise ValueError(
            f"Ambiguous library origin for {parts[0]}. Choose a local file explicitly."
        )
    return parts


def _child(directory, name):
    base = directory / name
    if base.is_symlink():
        raise ValueError(f"Linked library directory for {name}.")
    init = base / "__init__.py"
    found = []
    for path, kind in [
        (init, "package"),
        (base.with_suffix(".py"), "source"),
        *((base.with_suffix(s), "extension") for s in EXTENSION_SUFFIXES),
    ]:
        if path.is_symlink():
            raise ValueError(f"Linked library file for {name}.")
        if path.is_file():
            found.append((kind, path))
    if len(found) > 1:
        raise ValueError(f"Ambiguous library origin for {name}.")
    if found:
        return found[0]
    if base.is_dir():
        return "namespace", base
    return None


def _walk(parts):
    directories = _roots()
    prefix = []
    for part in parts:
        found = [
            entry for directory in directories if (entry := _child(directory, part))
        ]
        concrete = [entry for entry in found if entry[0] != "namespace"]
        if len(concrete) > 1:
            raise ValueError(f"Ambiguous library origin for {part}.")
        if not found:
            return
        prefix.append(part)
        kind, path = (concrete or found)[0]
        yield _stdlib._entry(".".join(prefix), kind, path)
        if kind == "package":
            directories = [path.parent]
        elif kind == "namespace":
            directories = [p for _, p in found]
        else:
            return


def resolve(target):
    """Split the longest installed module prefix from a public member."""
    entries = list(_walk(_validate(target)))
    if not entries:
        raise ValueError(f"Unknown installed module: {target}")
    module = entries[-1]["name"]
    # A package may define a function named like a child file (pendulum.date).
    # A longer target still explicitly addresses a member of that child.
    if module == target and len(entries) > 1 and entries[-2]["kind"] == "package":
        parent, _, name = module.rpartition(".")
        if any(
            s["name"] == name
            and s["kind"] in ("function", "class")
            and "defined_in" not in s
            for s in describe(parent)["symbols"]
        ):
            return parent, name
    return module, target[len(module) + 1 :]


def _entries(module):
    entries = list(_walk(_validate(module)))
    if not entries or entries[-1]["name"] != module:
        raise ValueError(f"Unknown installed module: {module}")
    return entries


def inventory(module):
    """Stay inside the selected package, listing one level at a time."""
    entries = _entries(module)
    selected = entries[-1]
    if selected["kind"] in ("namespace", "package"):
        path = Path(selected["origin"])
        directory = path if selected["kind"] == "namespace" else path.parent
        for name, kind, file in sorted(_stdlib._children(directory)):
            if _public(name):
                entries.append(_stdlib._entry(module + "." + name, kind, file))
    return entries


class _Revision:
    """Keep the exact read set for the short interval across a trusted import."""

    def __init__(self):
        self.digest = hashlib.sha256()
        self.paths = []

    def unchanged(self):
        current = _Revision()
        for path in self.paths:
            if path.is_symlink():
                return False
            _record(current, path)
        return self.digest.digest() == current.digest.digest()


def describe(module, *, use_stubs=True, _revision=None):
    entries = _entries(module)
    item = entries[-1]
    path = Path(item["origin"])
    root = path.parents[module.count(".") + int(item["kind"] == "package")]
    revision = _revision or _Revision()
    for parent in entries[:-1]:
        if parent["kind"] == "package":
            _record(revision, Path(parent["origin"]))
    item.update(root=str(root), diagnostics=[])
    scopes = {}
    _read(item, use_stubs, revision, (), set(), scopes)
    loaded = {}

    def load(target):
        if target in loaded:
            return loaded[target]
        if len(loaded) >= 32 or target.split(".")[0] in sys.stdlib_module_names:
            return None
        loaded[target] = None
        try:
            loaded[target] = _type_scope(target, use_stubs, revision)
        except (SyntaxError, ValueError, OSError, RecursionError) as exc:
            item["diagnostics"].append(f"{target}: cannot read type evidence ({exc}).")
        return loaded[target]

    _callable_values(item, scopes, load)
    _type_evidence.enrich(item, scopes, load)
    item["revision"] = revision.digest.hexdigest()
    return item


def _callable_values(item, scopes, load):
    """Recognize declared instances through their class's own __call__."""
    for symbol in item["symbols"]:
        if (
            symbol["kind"] != "constant"
            or not symbol["returns"]
            or "." in symbol["name"]
        ):
            continue
        module = symbol.get("defined_in", item["name"])
        scope = scopes.get((module, symbol["source"]))
        if not scope:
            continue
        head = symbol["returns"].partition("[")[0]
        for _ in range(4):
            if head in scope.classes:
                break
            root, dot, tail = head.partition(".")
            if root not in scope.imports:
                break
            target, _, head = (scope.imports[root] + dot + tail).rpartition(".")
            scope = load(target)
            if not scope:
                break
        if not scope or head not in scope.classes:
            continue
        cls = scope.classes[head]
        calls = [
            n
            for n in cls.body
            if isinstance(n, ast.FunctionDef) and n.name == "__call__"
        ]
        if not calls or any(
            any(
                not isinstance(d, (ast.Name, ast.Attribute))
                or ast.unparse(d).split(".")[-1] != "overload"
                for d in n.decorator_list
            )
            for n in calls
        ):
            continue
        if any(
            _hide_default(key) or key.startswith("_")
            for fn in calls
            for key, _, _, _ in _stubs.parameters(fn)
        ):
            continue
        declared = scope.module + "." + head
        if any(scope.qualified(base) == "numpy.ufunc" for base in cls.bases):
            # Extension dispatchers do not have inspect.Signature. Offer
            # only required operands, never out buffers, masks or dtype hooks.
            arity = {}
            for fn in cls.body:
                if (
                    isinstance(fn, ast.FunctionDef)
                    and fn.name in {"nin", "nout"}
                    and isinstance(fn.returns, ast.Subscript)
                ):
                    hint = fn.returns
                    if scope.qualified(hint.value) == "typing.Literal" and isinstance(
                        hint.slice, ast.Constant
                    ):
                        arity[fn.name] = hint.slice.value
            count = arity.get("nin")
            if type(count) is not int or not 1 <= count <= 32 or arity.get("nout") != 1:
                continue
            if any(len(fn.args.posonlyargs) < count + 1 for fn in calls):
                continue
            operands = calls[0].args.posonlyargs[1 : count + 1]
            fields = [
                dict(_stdlib._parameter(arg, "POSITIONAL_ONLY"), annotation="ArrayLike")
                for arg in operands
            ]
            signature = (
                "(" + ", ".join(f"{p['name']}: ArrayLike" for p in fields) + ", /)"
            )
            symbol.update(
                kind="function",
                signature=signature,
                parameters=fields,
                returns="",
                reason="",
                instance_type="numpy.ufunc",
                operands=count,
                doc="One result. Pass each numeric operand as a JSON number or array. Optional output buffers and dispatch settings are unavailable.",
            )
        else:
            symbol.update(kind="function", reason="", instance_type=declared)
            _stdlib._call(symbol, calls, True)
        symbol["call_declaration"] = declared + ".__call__"


def _record(revision, path):
    info = path.stat()
    revision.paths.append(path)
    revision.digest.update(
        repr((str(path), info.st_size, info.st_mtime_ns, info.st_ino)).encode()
    )
    if path.suffix in (".py", ".pyi"):
        if info.st_size > 4 * 1024 * 1024:
            raise ValueError("File exceeds the 4 MiB static inspection limit.")
        data = path.read_bytes()
        revision.digest.update(data)
        return data


def _linked_stub(file, parts):
    # A search root may be reached through the interpreter's lib64 symlink.
    levels = len(parts) - int(file.name != "__init__.pyi")
    return file.is_symlink() or any(p.is_symlink() for p in file.parents[:levels])


def _type_scope(module, use_stubs, revision):
    """Read a type dependency without admitting it as an executable module."""
    parts = module.split(".")
    if len(parts) > 32 or not all(part.isidentifier() for part in parts):
        return None
    chain = list(_walk(parts))
    source = None
    if chain and chain[-1]["name"] == module and chain[-1]["kind"] != "namespace":
        source = Path(chain[-1]["origin"])
    if use_stubs and (file := _stubs.find_stub(module, source, search_roots=_roots())):
        if _linked_stub(file, parts):
            raise ValueError("Linked type dependency.")
        _record(revision, file)
        return _type_evidence.Scope(
            _stubs.parse_stub(file),
            module,
            file.name == "__init__.pyi",
            _stubs.provenance(file),
        )
    if source and source.suffix == ".py":
        tree = _stubs.active_source(
            ast.parse(_record(revision, source), filename=str(source))
        )
        return _type_evidence.Scope(
            tree, module, source.name == "__init__.py", "source"
        )
    return None


def _read(item, use_stubs, revision, parents, visited, scopes):
    module = item["name"]
    path = Path(item["origin"])
    item.update(doc="", symbols=[], exports=None)
    if item["kind"] == "namespace":
        item["reason"] = "Namespace package. Choose a child module."
        return
    symbols = {}
    exports = None
    links = {}
    lazy = {}
    blocked = {}
    for stub in (False, True):
        try:
            if stub:
                if not use_stubs:
                    continue
                file = _stubs.find_stub(module, path, search_roots=_roots())
                if file is None and item["kind"] == "extension":
                    file = path.parent / module.split(".")[-1] / "__init__.pyi"
                    if not file.is_file():
                        continue
                if file is None:
                    continue
                if _linked_stub(file, module.split(".")):
                    raise ValueError("Linked stub file or directory.")
                _record(revision, file)
                tree = _stubs.parse_stub(file)
                provenance = _stubs.provenance(file)
            else:
                data = _record(revision, path)
                if data is None:
                    continue
                tree = ast.parse(data.decode("utf-8-sig"), filename=str(path))
                _stubs.active_source(tree)
                provenance = "source"
            item["doc"] = item["doc"] or ast.get_docstring(tree) or ""
            if exports is None:
                exports = _stdlib._exports(tree.body)
            scopes[module, provenance] = _type_evidence.Scope(
                tree, module, item["kind"] == "package", provenance
            )
            protected = {}
            _protect(tree, protected)
            _stdlib._merge(item, symbols, tree, provenance, exports)
            for name, reason in protected.items():
                # A discarded, incompatible stub cannot add inputs to the
                # selected implementation. Runtime binding is checked again.
                if not stub or symbols.get(name, {}).get("source") != "source":
                    blocked[name] = reason
            if len(parents) < 2:
                _links(tree, item, exports, links, stub)
                if (
                    exports
                    and not stub
                    and any(
                        isinstance(node, ast.FunctionDef) and node.name == "__getattr__"
                        for node in tree.body
                    )
                ):
                    # Only a public name with a matching package-local type
                    # import is a candidate. Never call the module hook here.
                    typed = ast.Module(
                        body=[
                            n
                            for n in tree.type_only
                            if isinstance(n, ast.ImportFrom) and n.level
                        ],
                        type_ignores=[],
                    )
                    _links(typed, item, exports, lazy, True)
        except (SyntaxError, ValueError, OSError, RecursionError) as exc:
            item["diagnostics"].append(str(exc))
    for target, aliases in [*links.items(), *lazy.items()]:
        deferred = lazy.get(target) is aliases
        if target in parents:
            continue
        if len(visited) >= 64:
            item["diagnostics"].append("Stopped after 64 re-export targets.")
            break
        try:
            visited.add((module, target))
            chain = list(_walk(target.split(".")))
            if not chain or chain[-1]["name"] != target:
                continue
            origin = chain[-1]
            origin["diagnostics"] = item["diagnostics"]
            for parent in chain[:-1]:
                if parent["kind"] == "package" and parent["name"] not in (
                    *parents,
                    module,
                ):
                    _record(revision, Path(parent["origin"]))
            _read(origin, use_stubs, revision, (*parents, module), visited, scopes)
            for member in origin["symbols"]:
                base, dot, tail = member["name"].partition(".")
                for public in aliases.get(base, [base] if "*" in aliases else []):
                    if exports is not None and public not in exports:
                        continue
                    name = public + dot + tail
                    if deferred and (
                        not _public(public) or member["kind"] in {"unknown", "constant"}
                    ):
                        continue
                    if member.get("requires_own_interface"):
                        blocked[name] = member["reason"]
                    symbols.setdefault(
                        name,
                        dict(
                            member,
                            name=name,
                            **({"lazy_export": True} if deferred else {}),
                            defined_in=member.get("defined_in", target),
                            original=member.get("original", member["name"]),
                        ),
                    )
        except (ValueError, OSError) as exc:
            item["diagnostics"].append(str(exc))
    for name, symbol in symbols.items():
        if (parent := symbol.get("constructor")) and parent in blocked:
            blocked[name] = blocked[parent]
        if symbol["kind"] == "constant" and _hide_default(name):
            symbol["value"] = ""
        if name in blocked:
            symbols[name] = dict(
                _stdlib._symbol(name, symbol["kind"], symbol["source"]),
                reason=blocked[name],
                requires_own_interface=True,
            )
    item["exports"] = sorted(exports) if exports is not None else None
    _stdlib._finish(item, symbols, exports)


def _links(tree, item, exports, links, stub):
    module = item["name"]
    package = module if item["kind"] == "package" else module.rpartition(".")[0]
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        try:
            target = resolve_name("." * node.level + (node.module or ""), package)
        except ImportError:
            continue
        if target == module or target.partition(".")[0] in sys.stdlib_module_names:
            continue
        for alias in node.names:
            if (
                target.partition(".")[0] != module.partition(".")[0]
                and alias.name != "*"
                and (alias.asname or alias.name) not in (exports or ())
            ):
                continue
            public = alias.asname or alias.name
            if public == "*" or (
                _public(public)
                and (
                    public in (exports or ())
                    or (
                        exports is None
                        and (alias.asname or (not stub and module == package))
                    )
                )
            ):
                links.setdefault(target, {}).setdefault(alias.name, []).append(public)


def _protect(tree, blocked):
    """Restrict authored interfaces and inputs before exposing any overload."""
    surfaces = {"get", "post", "cli", "ui", "page", "site", "stream", "pwa"}
    aliases = {"hug"}
    direct = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            aliases.update(a.asname or a.name for a in node.names if a.name == "hug")
        elif isinstance(node, ast.ImportFrom) and node.module == "hug":
            direct.update(a.asname or a.name for a in node.names if a.name in surfaces)
            if any(a.name == "*" for a in node.names):
                direct.update(surfaces)
    decorators = direct | {f"{a}.{s}" for a in aliases for s in surfaces}

    def check(node, prefix=""):
        if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            return
        name = prefix + node.name
        if prefix and node.name in ("__init__", "__new__"):
            name = prefix[:-1]
        if any(
            ast.unparse(d.func if isinstance(d, ast.Call) else d) in decorators
            for d in node.decorator_list
        ):
            blocked[name] = "Use the authored Hug interface for this declaration."
        if isinstance(node, ast.ClassDef):
            if not prefix:
                for child in node.body:
                    check(child, name + ".")
            return
        args = node.args
        # A trailing implementation detail with a Python default can
        # remain entirely absent from the public call. Never shift later
        # positional fields over it, or expose the expression in a stub.
        while (
            args.args
            and args.defaults
            and args.vararg is None
            and args.args[-1].arg.startswith("_")
            and not _sensitive(args.args[-1].arg)
        ):
            args.args.pop()
            args.defaults.pop()
        for param, _, _, _ in _stubs.parameters(node):
            if param.startswith("_") or _sensitive(param):
                blocked[name] = (
                    "Private or sensitive inputs require a reviewed Python wrapper."
                )
        for fields, defaults in (
            (args.posonlyargs + args.args, args.defaults),
            (args.kwonlyargs, args.kw_defaults),
        ):
            for index, default in enumerate(defaults):
                if default is not None and _hide_default(
                    fields[index - len(defaults)].arg
                ):
                    defaults[index] = ast.Constant(...)

    for node in tree.body:
        check(node)


if __name__ == "__main__":
    # Called only when the file-only catalog found no match. Do not
    # reinterpret ambiguity or failed project selection as an import.
    target = sys.argv[1]
    if target.partition(".")[0] not in sys.stdlib_module_names:
        try:
            module, symbol = resolve(target)
            if symbol and not any(
                item["name"] == symbol for item in describe(module)["symbols"]
            ):
                sys.exit(1)
        except (OSError, ValueError, RecursionError):
            sys.exit(1)
