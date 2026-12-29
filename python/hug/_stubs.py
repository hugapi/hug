"""File-only stub lookup. Never import a target, run finders or evaluate a stub."""

import ast
import inspect
import operator
import os
import sys
from functools import cache
from pathlib import Path

_TYPESHED = Path(__file__).with_name("_typeshed")


def _overrides():
    for directory in os.environ.get("HUG_STUB_PATH", "").split(os.pathsep):
        if directory:
            yield Path(directory).absolute()


def provenance(path: Path) -> str:
    if path.is_relative_to(_TYPESHED):
        return "typeshed"
    if any(path.absolute().is_relative_to(root) for root in _overrides()):
        return "override"
    if any(part.endswith("-stubs") for part in path.parts):
        return "stub-package"
    return "adjacent"


@cache
def _versions():
    from ._typeshed_info import VERSIONS

    result = {}
    for line in VERSIONS.splitlines():
        name, _, versions = line.partition("#")[0].partition(":")
        if versions:
            result[name] = tuple(
                tuple(map(int, v.split("."))) if v else ()
                for v in versions.strip().split("-")
            )
    return result


def _supported(module):
    versions = _versions()
    while module:
        if module in versions:
            first, last = versions[module]
            version = sys.version_info[:2]
            return first <= version and (not last or version <= last)
        module = module.rpartition(".")[0]
    return False


def _candidates(base):
    return base / "__init__.pyi", base.with_suffix(".pyi")


def _lookup(base):
    for candidate in _candidates(base):
        if candidate.is_file():
            return candidate
    return None


def _stdlib(source):
    if source is None:
        return True
    # A local math.py must not inherit the interpreter's math contract.
    root = Path(os.__file__).parent
    return (
        source.is_relative_to(root)
        and not {"site-packages", "dist-packages"}.intersection(source.parts)
    ) or source.parent == Path(sys.base_prefix) / "DLLs"


def find_stub(
    module: str, source: Path | None = None, *, search_roots=()
) -> Path | None:
    """Resolve a dotted name in this interpreter, optionally pinned to a source."""
    parts = module.split(".")
    if not all(part.isidentifier() for part in parts):
        return None
    for directory in _overrides():
        if path := _lookup(directory.joinpath(*parts)):
            return path

    if parts[0] in sys.stdlib_module_names and _stdlib(source):
        if _supported(module) and (path := _lookup(_TYPESHED.joinpath(*parts))):
            return path
        if source is None:
            return None

    roots = list(
        dict.fromkeys(
            [*search_roots, *(Path(p) for p in sys.path if isinstance(p, str))]
        )
    )
    if source is not None:
        # CPython extension suffixes may have multiple dots.
        adjacent = (
            source.with_suffix(".pyi")
            if source.suffix in (".py", ".pyw", ".pyi")
            else source.with_name(source.name.split(".")[0] + ".pyi")
        )
        root = source.parent
        if adjacent.name == "__init__.pyi":
            root = root.parent
        for _ in parts[1:]:
            root = root.parent
        if root not in roots:
            roots.insert(0, root)

    for directory in roots:
        # A namespace portion can own its stub package below the top level.
        for index, part in enumerate(parts):
            package = directory.joinpath(*parts[:index], part + "-stubs")
            if not package.is_dir():
                continue
            rest = parts[index + 1 :]
            init = package / "__init__.pyi"
            if rest:
                if path := _lookup(package.joinpath(*rest)):
                    return path
            elif init.is_file():
                return init
            marker = package / "py.typed"
            if init.is_file() and not (
                marker.is_file()
                and marker.stat().st_size <= 4096
                and b"partial" in marker.read_bytes().splitlines()
            ):
                return None

    if source is not None:
        return adjacent if adjacent.is_file() else None
    for directory in roots:
        if path := _lookup(directory.joinpath(*parts)):
            return path
    return None


_COMPARE = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


def _condition(node, names, checking):
    """Closed expression language. Unknown conditions stay as If nodes."""

    def read(child):
        return _condition(child, names, checking)

    match node:
        case ast.Name() | ast.Attribute():
            root, dot, tail = ast.unparse(node).partition(".")
            name = names.get(root, root) + dot + tail
            return {
                "sys.version_info": sys.version_info,
                "sys.version_info.major": sys.version_info[0],
                "sys.version_info.minor": sys.version_info[1],
                "sys.platform": sys.platform,
                "sys.implementation.name": sys.implementation.name,
                "os.name": os.name,
                "TYPE_CHECKING": checking,
                "typing.TYPE_CHECKING": checking,
                "typing_extensions.TYPE_CHECKING": checking,
            }[name]
        case ast.Call(
            ast.Attribute(value, "startswith"), [ast.Constant(str() as prefix)], []
        ):
            platform = read(value)
            if isinstance(platform, str):
                return platform.startswith(prefix)
            raise ValueError
        case ast.Subscript(value, ast.Slice(start, end, None)):
            return read(value)[
                slice(
                    read(start) if start else None,
                    read(end) if end else None,
                )
            ]
        case ast.Subscript(value, index):
            return read(value)[read(index)]
        case ast.Compare(left, ops, rest):
            a = read(left)
            for op, item in zip(ops, rest):
                b = read(item)
                if not _COMPARE[type(op)](a, b):
                    return False
                a = b
            return True
        case ast.UnaryOp(ast.Not(), value):
            return not read(value)
        case ast.BoolOp(op, values):
            return (all if isinstance(op, ast.And) else any)(read(v) for v in values)
        case ast.Constant() | ast.Tuple() | ast.List():
            return ast.literal_eval(node)
    raise ValueError


def _active(body, names, checking, type_only=None):
    """Filter declaration lists only. Never descend into a function body."""
    for node in body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.partition(".")[0]
                names[alias.asname or root] = alias.name if alias.asname else root
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names[alias.asname or alias.name] = (
                    "." * node.level + f"{node.module}.{alias.name}"
                )
        elif isinstance(node, ast.ClassDef):
            node.type_only = []
            node.body = list(_active(node.body, names.copy(), checking, node.type_only))
        elif isinstance(node, ast.If):
            try:
                active = bool(_condition(node.test, names, checking))
            except (LookupError, ValueError, TypeError, OverflowError):
                yield node
                continue
            if type_only is not None:
                try:
                    typed = bool(_condition(node.test, names, True))
                except (LookupError, ValueError, TypeError, OverflowError):
                    typed = active
                if typed != active:
                    type_only.extend(
                        _active(node.body if typed else node.orelse, names.copy(), True)
                    )
            yield from _active(
                node.body if active else node.orelse, names, checking, type_only
            )
            continue
        yield node


def active_source(tree):
    """Select runtime declarations. Keep type-only imports out of discovery."""
    tree.type_only = []
    tree.body = list(_active(tree.body, {}, False, tree.type_only))
    return tree


def parse_stub(path: Path) -> ast.Module:
    """Return a fresh, interpreter-specific syntax tree, with no target imports."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    tree.body = list(_active(tree.body, {}, True))
    return tree


def overloads(
    tree: ast.Module, qualname: str
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]:
    """All matching signatures in declaration order, including singletons."""
    *owners, name = qualname.split(".")
    body = tree.body
    for owner in owners:
        body = [
            item
            for cls in body
            if isinstance(cls, ast.ClassDef) and cls.name == owner
            for item in cls.body
        ]
    return tuple(
        node
        for node in body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


def alternatives(tree: ast.Module, qualname: str) -> list[str]:
    """Display declarations without copying bodies or exposing default values."""
    result = []
    for node in overloads(tree, qualname):
        args = node.args
        display = ast.arguments(
            posonlyargs=args.posonlyargs,
            args=args.args,
            vararg=args.vararg,
            kwonlyargs=args.kwonlyargs,
            kw_defaults=[ast.Constant(...) if d else None for d in args.kw_defaults],
            kwarg=args.kwarg,
            defaults=[ast.Constant(...) for _ in args.defaults],
        )
        returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
        result.append(f"({ast.unparse(display)}){returns}")
    return result


def aliases(tree: ast.Module) -> dict[str, ast.expr]:
    """Local type aliases and renamed typing imports, without following imports."""
    result = {}
    ambiguous = set()

    def bind(name, value):
        if name in result:
            ambiguous.add(name)
        result[name] = value

    for item in tree.body:
        match item:
            case ast.Import(names=names):
                for name in names:
                    if name.asname and name.name in (
                        "builtins",
                        "typing",
                        "typing_extensions",
                    ):
                        bind(name.asname, ast.Name(id=name.name, ctx=ast.Load()))
            case ast.ImportFrom(
                module="typing" | "typing_extensions" | "collections.abc" | "builtins",
                names=names,
                level=0,
            ):
                for name in names:
                    if name.asname and name.asname != name.name:
                        bind(name.asname, ast.Name(id=name.name, ctx=ast.Load()))
            case ast.Assign(targets=[ast.Name(name)], value=value):
                bind(name, value)
            case ast.AnnAssign(
                target=ast.Name(name), annotation=annotation, value=value
            ) if value and ast.unparse(annotation).split(".")[-1] == "TypeAlias":
                bind(name, value)
            case _:
                if hasattr(ast, "TypeAlias") and isinstance(item, ast.TypeAlias):
                    bind(item.name.id, item.value)
    # An active stub can still contain conflicting declarations. Never
    # pick the last one merely because the parser encountered it last.
    for name in ambiguous:
        del result[name]
    return result


def parameters(node):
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
