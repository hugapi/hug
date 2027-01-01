"""Describe an explicitly selected installed library without importing it."""

import ast
import hashlib
import sys
import sysconfig
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import resolve_name
from pathlib import Path

from . import _stdlib, _stubs, _type_evidence
from ._object_inputs import sensitive_name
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
    member = target[len(module) + 1 :]
    if len(entries) > 1 and entries[-2]["kind"] == "package":
        parent, _, name = module.rpartition(".")
        # Prefer a real child declaration. A package may also export a
        # class under its submodule's name (pkg.reader.reader -> pkg.reader).
        if member:
            if "." in member:
                return module, member
            child = {s["name"] for s in describe(module)["symbols"]}
            if member in child or name + "." + member not in child:
                return module, member
        public = name + "." + member if member else name
        for symbol in describe(parent)["symbols"]:
            if symbol["name"] != public:
                continue
            if not member and symbol["kind"] in ("function", "class"):
                return parent, public
            if (
                member
                and symbol.get("defined_in") == module
                and symbol.get("original") == public
            ):
                return parent, public
    return module, member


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
    _read(item, use_stubs, revision, (), set(), scopes, {})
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

    _inherited_constructors(item, scopes, revision, use_stubs)
    _callable_values(item, scopes, load)
    _type_evidence.enrich(item, scopes, load)
    item["revision"] = revision.digest.hexdigest()
    return item


def _inherited_constructors(item, scopes, revision, use_stubs):
    """Follow package-local aliases only when every base reaches one initializer."""
    package = item["name"].partition(".")[0]
    modules = {}
    owners = {}
    builtins = None

    numeric_bases = {}

    def read(module):
        if module not in modules:
            if len(modules) >= 32 or module.partition(".")[0] != package:
                return None
            chain = list(_walk(module.split(".")))
            if not chain or chain[-1]["name"] != module:
                return None
            path = Path(chain[-1]["origin"])
            if path.suffix != ".py":
                return None
            for entry in chain[:-1]:
                if (
                    entry["kind"] == "package"
                    and Path(entry["origin"]) not in revision.paths
                ):
                    _record(revision, Path(entry["origin"]))
            tree = _stubs.active_source(ast.parse(_record(revision, path)))
            blocked = {}
            _protect(tree, blocked)
            is_package = path.name == "__init__.py"
            imports = _type_evidence._imports(
                tree, module if is_package else module.rpartition(".")[0]
            )
            modules[module] = _bindings(tree.body), imports, blocked
            scopes.setdefault(
                (module, "source"),
                _type_evidence.Scope(tree, module, is_package, "source"),
            )
        return modules[module]

    def reference(module, imports, node):
        if not isinstance(node, (ast.Name, ast.Attribute)):
            return None
        root, dot, tail = ast.unparse(node).partition(".")
        return imports.get(root, module + "." + root) + dot + tail

    def owner(path, depth=0):
        if not path or depth > 20 or len(owners) >= 128:
            return None
        if path in owners:
            return owners[path]
        owners[path] = None
        module, _, name = path.rpartition(".")
        if not module or module.partition(".")[0] != package:
            return None
        attr = None
        data = read(module)
        if not data:
            attr = name
            module, _, name = module.rpartition(".")
            data = read(module)
        if not data:
            return None
        bindings, imports, blocked = data
        cls = bindings.get(name)
        if isinstance(cls, ast.ImportFrom) and name in imports:
            target = imports[name] + ("." + attr if attr else "")
            result = owner(target, depth + 1)
        elif (
            not isinstance(cls, ast.ClassDef)
            or cls.decorator_list
            or cls.keywords
            or name in blocked
        ):
            return None
        else:
            members = _bindings(cls.body)
            if attr:
                field = members.get(attr)
                if not isinstance(field, (ast.Assign, ast.AnnAssign)):
                    return None
                result = owner(reference(module, imports, field.value), depth + 1)
            elif "__new__" in members:
                return None
            elif "__init__" in members:
                fn = members["__init__"]
                if (
                    not isinstance(fn, ast.FunctionDef)
                    or fn.decorator_list
                    or not (fn.args.posonlyargs or fn.args.args)
                ):
                    return None
                result = module, name, fn
            elif (
                use_stubs
                and len(cls.bases) == 1
                and isinstance(cls.bases[0], ast.Name)
                and cls.bases[0].id in ("int", "float")
                and cls.bases[0].id not in bindings
                and not {"__init__", "__new__"}.intersection(_bindings(cls.type_only))
            ):
                # Only the direct subclass can use these builtin slots. Do not
                # propagate this exception through a further inheritance chain.
                numeric_bases[module, name] = cls.bases[0].id
                return None
            elif 1 <= len(cls.bases) <= 12:
                bases = {
                    owner(reference(module, imports, base), depth + 1)
                    for base in cls.bases
                }
                result = bases.pop() if len(bases) == 1 else None
            else:
                return None
        owners[path] = result
        return result

    for symbol in item["symbols"]:
        if (
            symbol["kind"] != "class"
            or symbol["source"] != "source"
            or not symbol["reason"].startswith("No explicit constructor")
            or symbol.get("requires_own_interface")
        ):
            continue
        module = symbol.get("defined_in", item["name"])
        name = symbol.get("original", symbol["name"])
        try:
            result = owner(module + "." + name)
            if base := numeric_bases.get((module, name)):
                if builtins is None:
                    path = _stubs._TYPESHED / "builtins.pyi"
                    _record(revision, path)
                    builtins = _stubs.parse_stub(path)
                methods = _stubs.overloads(builtins, base + ".__new__")
                if methods:
                    symbol.update(
                        reason="",
                        constructor="builtins." + base,
                        declaration_module="builtins",
                    )
                    line = symbol["line"]
                    _stdlib._call(symbol, methods, True)
                    # The bundled line is not a location in the installed package.
                    for variant in [symbol, *symbol.get("variants", ())]:
                        variant["line"] = line
        except (ValueError, SyntaxError, RecursionError, OSError):
            continue
        if result:
            defining, parent, fn = result
            symbol.update(
                reason="",
                declaration_module=defining,
                constructor=defining + "." + parent,
            )
            _stdlib._call(symbol, [fn], True)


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


def _bindings(body):
    """Only a single unconditional binding can establish a class identity."""
    result = {}

    def record(name, node):
        result[name] = None if name in result else node

    def visit(node, direct=False):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            record(node.name, node if direct else None)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                record(
                    alias.asname or alias.name.partition(".")[0],
                    node if direct else None,
                )
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            record(node.id, None)
        elif direct and isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                record(targets[0].id, node)
            else:
                for target in targets:
                    visit(target)
        else:
            for child in ast.iter_child_nodes(node):
                visit(child)

    for stmt in body:
        visit(stmt, True)
    return {} if "*" in result else result


def _reference(node, imports):
    if isinstance(node, ast.AnnAssign):
        root, dot, tail = ast.unparse(node.annotation).partition(".")
        if imports.get(root, root) + dot + tail not in (
            "typing.TypeAlias",
            "typing_extensions.TypeAlias",
        ):
            return None
    elif not isinstance(node, ast.Assign):
        return None
    return node.value


def _class_aliases(tree, item, exports, bindings):
    module = item["name"]
    package = module if item["kind"] == "package" else module.rpartition(".")[0]
    imports = _type_evidence._imports(tree, package)
    classes = {
        name: node
        for name, node in bindings.items()
        if isinstance(node, ast.ClassDef) and _public(name)
    }
    aliases = {}
    for name, node in bindings.items():
        if not _public(name) or exports is not None and name not in exports:
            continue
        value = _reference(node, imports)
        attr = ""
        if isinstance(value, ast.Attribute) and _public(value.attr):
            value, attr = value.value, value.attr
        if not isinstance(value, ast.Name):
            continue
        source = bindings.get(value.id)
        if not source or source.lineno >= node.lineno:
            continue
        if value.id in classes:
            target, base = module, value.id
        elif isinstance(source, ast.ImportFrom) and value.id in imports:
            target, _, base = imports[value.id].rpartition(".")
            if (
                not _public(base)
                or target.partition(".")[0] != module.partition(".")[0]
            ):
                continue
        else:
            continue
        if len(aliases) >= 128:
            item["diagnostics"].append("Stopped after 128 class alias candidates.")
            break
        aliases[name] = target, base, attr
    return classes, aliases, imports


def _dataclass_options(node, name, bindings, line):
    """Recognize only direct standard-library imports and literal options."""
    ref = node.func if isinstance(node, ast.Call) else node
    match ref:
        case ast.Name(id=member) if member == name:
            source = bindings.get(name)
            if (
                not isinstance(source, ast.ImportFrom)
                or source.level
                or source.module != "dataclasses"
            ):
                return None
        case ast.Attribute(value=ast.Name(id="dataclasses"), attr=member) if (
            member == name
        ):
            name = "dataclasses"
            source = bindings.get(name)
            if not isinstance(source, ast.Import):
                return None
        case _:
            return None
    if source.lineno >= line or not any(
        a.name == name and not a.asname for a in source.names
    ):
        return None
    if not isinstance(node, ast.Call):
        return {}
    if node.args or any(not isinstance(k.value, ast.Constant) for k in node.keywords):
        return None
    options = {k.arg: k.value for k in node.keywords}
    return options if len(options) == len(node.keywords) else None


def _dataclass_signature(cls, bindings):
    """Model generated scalar inputs only when every field is understood."""
    if (
        len(cls.decorator_list) != 1
        or cls.bases
        or cls.keywords
        or cls.type_only
        or getattr(cls, "type_params", ())
    ):
        return
    options = _dataclass_options(
        cls.decorator_list[0], "dataclass", bindings, cls.lineno
    )
    if (
        options is None
        or options.keys() - {"frozen", "slots", "kw_only", "init"}
        or any(type(o.value) is not bool for o in options.values())
        or ("init" in options and not options["init"].value)
    ):
        return
    keyword_only = "kw_only" in options and options["kw_only"].value
    args = ast.arguments(
        posonlyargs=[],
        args=[],
        vararg=None,
        kwonlyargs=[],
        kw_defaults=[],
        kwarg=None,
        defaults=[],
    )
    scalars = {"str": str, "int": int, "float": float, "bool": bool}
    # Reject duplicate fields and class-local shadows of annotation or field names.
    names = {"field", "dataclasses", *scalars}
    for node in cls.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.decorator_list
                or node.name in {"__init__", "__new__"}
                or node.name in names
            ):
                return
            names.add(node.name)
            continue
        if not isinstance(node, ast.AnnAssign) or not node.simple:
            return
        name = node.target.id
        hint = node.annotation
        if (
            not _public(name)
            or _hide_default(name)
            or sensitive_name(name)
            or name in names
            or not isinstance(hint, ast.Name)
            or hint.id not in scalars
            or hint.id in bindings
        ):
            return
        names.add(name)
        default = node.value
        kw = keyword_only
        if isinstance(default, ast.Call):
            field = _dataclass_options(default, "field", bindings, cls.lineno)
            if field is None or field.keys() - {"default", "kw_only"}:
                return
            if "kw_only" in field:
                kw = field["kw_only"].value
                if type(kw) is not bool:
                    return
            default = field.get("default")
        if default is not None and (
            not isinstance(default, ast.Constant)
            or type(default.value) is not scalars[hint.id]
        ):
            return
        param = ast.arg(arg=name, annotation=hint)
        if kw:
            args.kwonlyargs.append(param)
            args.kw_defaults.append(default)
        else:
            args.args.append(param)
            if default is not None:
                args.defaults.append(default)
            elif args.defaults:
                return
    if args.args or args.kwonlyargs:
        fn = ast.FunctionDef(
            name="__init__",
            args=args,
            body=[],
            decorator_list=[],
            returns=None,
            lineno=cls.lineno,
        )
        return _stdlib._signature(fn, False, cls.name)


def _typed_constructors(classes, symbols, blocked):
    """Only fill a missing constructor on an actual runtime class."""
    ambiguous = set()
    constructors = {"__init__", "__new__"}
    for name, cls in classes.items():
        symbol = symbols.get(name)
        if (
            not symbol
            or symbol["kind"] != "class"
            or cls.decorator_list
            or cls.keywords
        ):
            continue
        if symbol["signature"] and not symbol.get("constructor"):
            continue
        members = _bindings(cls.body)
        if symbol.get("constructor") and len(cls.bases) == 1:
            # The shared reader flattens local inheritance to the original
            # owner. A conditional slot anywhere along the chain can shadow
            # it. Don't let a later stub restore that unverified form.
            base = cls.bases[0]
            if isinstance(base, ast.Subscript):
                base = base.value
            if constructors.intersection(members) or (
                isinstance(base, ast.Name) and base.id in ambiguous
            ):
                ambiguous.add(name)
                blocked[name] = (
                    "Unresolved inherited constructor. Use a Python wrapper."
                )
                continue
        if symbol["signature"] and symbol.get("constructor") != "object":
            continue
        # An unresolved conditional declaration cannot support object().
        if symbol.get("constructor") == "object" and constructors.intersection(
            members.keys() | _bindings(cls.type_only).keys()
        ):
            symbol.update(
                signature="",
                returns="",
                reason="Unresolved constructor. Use a Python wrapper.",
            )
            del symbol["constructor"]
        if constructors.intersection(members):
            continue
        methods = [
            fn
            for fn in cls.type_only
            if isinstance(fn, ast.FunctionDef) and fn.name in constructors
        ]
        if (
            len(methods) < 2
            or len({fn.name for fn in methods}) != 1
            or any(
                not _stdlib._decorated(fn, "overload")
                or len(fn.decorator_list) != 1
                or not (fn.args.posonlyargs or fn.args.args)
                for fn in methods
            )
        ):
            continue
        symbol.update(reason="", constructor="TYPE_CHECKING")
        _stdlib._call(symbol, methods, True)
        # Prefer an explicit scalar over a generic or object-only overload
        # when the call shapes match. Keep declaration order for selection.
        for index, variant in enumerate(symbol["variants"]):
            if _stdlib._shape(dict(variant, kind="class")) == _stdlib._shape(
                symbol
            ) and all(
                not field["required"]
                or field["annotation"] in {"str", "int", "float", "bool"}
                for field in variant["parameters"]
            ):
                symbol.update(variant, variant=index)
                break


def _inherited_stub_inputs(classes, symbols, tree, provenance, blocked):
    """Refine existing local calls only. A base stub cannot add a selection."""
    stubs = _bindings(tree.body)
    members = {}

    def plain(cls):
        return (
            isinstance(cls, ast.ClassDef)
            and not cls.decorator_list
            and not cls.keywords
            and not getattr(cls, "type_params", ())
        )

    def direct(cls, parent):
        return (
            plain(cls)
            and len(cls.bases) == 1
            and isinstance(cls.bases[0], ast.Name)
            and cls.bases[0].id == parent
        )

    def fields(cls):
        if cls not in members:
            members[cls] = _bindings([*cls.body, *cls.type_only])
        return members[cls]

    def declaration(declarations, child, parent, key):
        base = declarations.get(parent)
        if not plain(base) or base.bases:
            return None
        owner = fields(base)
        subclass = fields(declarations[child]) if child in declarations else {}
        fn = owner.get(key)
        if (
            key in subclass
            or "__init_subclass__" in owner
            or "__new__" in owner
            or "__new__" in subclass
            or "__getattribute__" in owner
            or "__getattribute__" in subclass
            or not isinstance(fn, ast.FunctionDef)
            or fn.decorator_list
            or not (fn.args.posonlyargs or fn.args.args)
        ):
            return None
        return fn

    for name, symbol in symbols.items():
        child, dot, method = name.partition(".")
        parent = symbol.get("method_owner" if dot else "constructor")
        if (
            not parent
            or symbol["source"] != "source"
            or not symbol["signature"]
            or symbol["reason"]
            or symbol["overloads"]
            or symbol["kind"] not in ("class", "method")
            or not direct(classes.get(child), parent)
            or (child in stubs and not direct(stubs[child], parent))
        ):
            continue
        target = parent + dot + method
        hint = symbols.get(target)
        if (
            not hint
            or hint["source"] != provenance
            or hint["reason"]
            or hint["overloads"]
            or _stdlib._shape(hint) != _stdlib._shape(symbol)
            or {child, name, parent, target}.intersection(blocked)
            or (dot and symbol["returns"])
            or any(p["annotation"] for p in symbol["parameters"])
            or not any(p["annotation"] for p in hint["parameters"])
        ):
            continue
        # Reject shadowing, decorators and ambiguous bindings even when the
        # selected signature happens to match. Never follow a second base.
        key = method or "__init__"
        if declaration(classes, child, parent, key) and (
            fn := declaration(stubs, child, parent, key)
        ):
            symbol.update(source=provenance)
            _stdlib._call(symbol, [fn], True)


def _read(item, use_stubs, revision, parents, visited, scopes, leaves):
    module = item["name"]
    path = Path(item["origin"])
    item.update(doc="", symbols=[], exports=None)
    if item["kind"] == "namespace":
        item["reason"] = "Namespace package. Choose a child module."
        return {}
    symbols = {}
    exports = None
    links = {}
    conditional = {}
    lazy = {}
    blocked = {}
    classes, aliases, imports = {}, {}, {}
    origins = {}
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
            if not stub:
                if item["kind"] == "package" or exports:
                    conditional = _conditional_imports(
                        tree.body,
                        module
                        if item["kind"] == "package"
                        else module.rpartition(".")[0],
                    )
                bindings = _bindings(tree.body)
                classes, aliases, imports = _class_aliases(
                    tree, item, exports, bindings
                )
                if len(parents) < 2:
                    for target, _, _ in aliases.values():
                        if target != module:
                            links.setdefault(target, {})
            # Retain the defining class internally even if only its alias is public.
            visible = None if exports is None else exports | classes.keys()
            _stdlib._merge(item, symbols, tree, provenance, visible)
            if not stub:
                _typed_constructors(classes, symbols, blocked)
            for name, reason in protected.items():
                # A discarded, incompatible stub cannot add inputs to the
                # selected implementation. Runtime binding is checked again.
                if not stub or symbols.get(name, {}).get("source") != "source":
                    blocked[name] = reason
            if stub and classes:
                _inherited_stub_inputs(classes, symbols, tree, provenance, blocked)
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
    alternatives = {}
    if len(parents) < 2:
        for name, paths in sorted(conditional.items()):
            if name not in symbols and name in (exports or ()):
                for path in sorted(paths):
                    links.setdefault(path.rpartition(".")[0], {})
    for target, reexports in [*links.items(), *lazy.items()]:
        deferred = lazy.get(target) is reexports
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
            # Different package branches can re-export the same leaf.
            # At the depth limit there are no parent-dependent re-exports.
            # Reuse those declarations only within this one review.
            leaf = len(parents) == 1
            key = (target, origin["origin"])
            if leaf and key in leaves:
                origin["symbols"], origins[target] = leaves[key]
            else:
                origins[target] = _read(
                    origin,
                    use_stubs,
                    revision,
                    (*parents, module),
                    visited,
                    scopes,
                    leaves,
                )
                if leaf:
                    leaves[key] = origin["symbols"], origins[target]
            for member in origin["symbols"]:
                base, dot, tail = member["name"].partition(".")
                if not dot and f"{target}.{base}" in conditional.get(base, ()):
                    alternatives[target, base] = (origin["kind"], member)
                for public in reexports.get(base, [base] if "*" in reexports else []):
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
        if owner := symbol.get("method_owner"):
            original = owner + "." + name.partition(".")[2]
            if owner in blocked or original in blocked:
                blocked[name] = blocked.get(owner) or blocked[original]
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
    local = {
        name: (cls, symbols[name], imports)
        for name, cls in classes.items()
        if name in symbols and symbols[name]["kind"] == "class"
    }
    origins[module] = local
    holders = {}
    for name, (target, base, attr) in aliases.items():
        declarations = origins.get(target, {})
        if base not in declarations or name in blocked or name not in symbols:
            continue
        holder, symbol, names = declarations[base]
        original = base
        if attr:
            if symbol.get("requires_own_interface") or holder.decorator_list:
                continue
            if holder not in holders:
                holders[holder] = _bindings(holder.body)
            members = holders[holder]
            ref = _reference(members.get(attr), names)
            if not isinstance(ref, ast.Name) or ref.id not in declarations:
                continue
            cls, symbol, _ = declarations[ref.id]
            if cls.lineno >= holder.lineno or (ref.id != attr and ref.id in members):
                continue
            original = ref.id
        # A stub for the public spelling can describe the constructor
        # of an aliased class. It cannot supply a runtime identity.
        public = symbols[name]
        if (
            not symbol.get("requires_own_interface")
            and public["kind"] == "class"
            and public["source"] != "source"
            and public["signature"]
            and not public["reason"]
        ):
            if symbol["signature"] and _stdlib._shape(public) != _stdlib._shape(symbol):
                item["diagnostics"].append(
                    f"{name}: ignored alias stub signature that differs from source."
                )
            elif symbol["signature"] or symbol["reason"].startswith(
                "No explicit constructor"
            ):
                symbol = dict(
                    public,
                    declaration_module=module,
                    doc=symbol["doc"] or public["doc"],
                )
        symbols[name] = dict(
            symbol,
            name=name,
            original=original,
            defined_in=target,
            class_alias=True,
            holder=(base, attr) if attr else None,
        )
    for name, paths in sorted(conditional.items()):
        if name not in symbols and (exports is None or name in exports):
            if name in (exports or ()) and name not in blocked:
                agreed = _agreement(name, paths, alternatives)
                if agreed:
                    symbols[name] = agreed
                    continue
            choices = ", ".join(sorted(paths)[:4])
            symbols[name] = dict(
                _stdlib._symbol(name, "unknown", "export"),
                # These spellings are hints only. Unlike conditional_origins,
                # they establish neither a signature nor an allowed live origin.
                conditional_candidates=[
                    path
                    for path in sorted(paths)
                    if path.rpartition(".")[2] == name
                    and all(map(_public, path.split(".")))
                ][:4]
                if name not in blocked
                else [],
                reason=f"Conditional import ({choices}). Review a public implementation separately or write a wrapper.",
            )
    if exports is not None:
        symbols = {
            name: s for name, s in symbols.items() if name.partition(".")[0] in exports
        }
    # Fill only an unresolved local class after explicit signatures and
    # aliases have settled. Never infer a shape for a re-export or a stub.
    if not parents:
        for name, cls in classes.items():
            symbol = symbols.get(name)
            if (
                symbol
                and symbol["kind"] == "class"
                and symbol["source"] == "source"
                and not symbol["signature"]
                and symbol["reason"].startswith("No explicit constructor")
                and (signature := _dataclass_signature(cls, bindings))
            ):
                symbol.update(signature, reason="", constructor="dataclass")
    item["exports"] = sorted(exports) if exports is not None else None
    _stdlib._finish(item, symbols, exports)
    return local


def _agreement(name, paths, alternatives):
    """Require identical direct declarations in every possible implementation."""
    origins = []
    signature = None
    source = None
    extensions = []
    for path in sorted(paths):
        module, _, original = path.rpartition(".")
        if original != name or (module, name) not in alternatives:
            return None
        kind, member = alternatives[module, name]
        if (
            member["kind"] != "function"
            or member["reason"]
            or member["overloads"]
            or "defined_in" in member
            or (kind, member["source"])
            not in {("source", "source"), ("extension", "adjacent")}
            or any(
                p["kind"] not in {"POSITIONAL_OR_KEYWORD", "KEYWORD_ONLY"}
                for p in member["parameters"]
            )
            or signature is not None
            and member["signature"] != signature
        ):
            return None
        origins.append(module)
        if kind == "extension":
            extensions.append(module)
        else:
            source = module, member
        signature = member["signature"]
    if source and len(origins) >= 2:
        return dict(
            source[1],
            original=name,
            conditional_origins=origins,
            conditional_extensions=extensions,
            defined_in=source[0],
        )


def _conditional_imports(body, package, *, branch=False):
    """Describe imports common to every arm without choosing a runtime origin."""
    found = {}
    imported = {}
    for node in body:
        if isinstance(node, ast.If):
            arms = [node.body, node.orelse]
        elif isinstance(node, ast.Try) and node.handlers:
            arms = [node.body, *(handler.body for handler in node.handlers)]
        elif branch and isinstance(node, ast.ImportFrom):
            try:
                origin = resolve_name("." * node.level + (node.module or ""), package)
            except ImportError:
                continue
            for alias in node.names:
                name = alias.asname or alias.name
                if origin.partition(".")[0] == package.partition(".")[0]:
                    imported[name] = f"{origin}.{alias.name}"
                if (
                    _public(name)
                    and origin.partition(".")[0] == package.partition(".")[0]
                ):
                    found.setdefault(name, set()).add(f"{origin}.{alias.name}")
            continue
        elif branch and isinstance(node, ast.Assign) and len(node.targets) == 1:
            # A cache may wrap the extension while the fallback decorates its
            # definition. The worker must still verify the unwrapped identity.
            target, call = node.targets[0], node.value
            if (
                isinstance(target, ast.Name)
                and _public(target.id)
                and isinstance(call, ast.Call)
                and len(call.args) == 1
                and isinstance(call.func, ast.Call)
                and isinstance(call.func.func, ast.Name)
                and call.func.func.id == "lru_cache"
                and isinstance(call.args[0], ast.Name)
                and call.args[0].id in imported
            ):
                found.setdefault(target.id, set()).add(imported[call.args[0].id])
            continue
        else:
            continue
        branches = [_conditional_imports(arm, package, branch=True) for arm in arms]
        for name in set.intersection(*(set(arm) for arm in branches)):
            found[name] = set.union(*(arm[name] for arm in branches))
    return found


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
                for child in getattr(node, "type_only", ()):
                    if isinstance(child, ast.FunctionDef) and child.name in (
                        "__init__",
                        "__new__",
                    ):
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
