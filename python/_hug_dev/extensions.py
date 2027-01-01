"""Public extension contract. Discovery only reads installed distribution data."""

import ast
import json
import keyword
import re
import sys
import tomllib
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    contextmanager,
    nullcontext,
)
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import StrEnum
from importlib import import_module
from pathlib import Path

from ._local_calls import validate_call as validate_call  # noqa: PLC0414 - public API

MIN_API = 1
API = 2
_COMMANDS = {
    "agents",
    "init",
    "extensions",
    "build",
    "install",
    "completion",
    "design",
    "example",
    "review",
    "diff",
    "dev",
    "inspect",
    "start",
    "profile",
    "serve",
    "deploy",
    "status",
    "rollback",
    "undeploy",
    "execution",
    "list",
    "adapt",
    "library",
    "check",
    "docs",
    "test",
    "run",
    "mcp",
    "tui",
    "ui",
    "web",
    "help",
    "lsp",
}


class Kind(StrEnum):
    DECORATOR = "decorator"
    COMMAND = "command"
    GROUP = "group"
    TYPE = "type"
    INTERFACE = "interface"
    PROTOCOL = "protocol"
    TRANSPORT = "transport"
    CONFIG = "config"
    BACKEND = "backend"
    PANEL = "studio"
    FLUTTER = "flutter"
    TUI = "tui"
    MCP = "mcp"
    DOCS = "docs"
    INSPECT = "inspect"
    FUNCTION = "function"


@dataclass(frozen=True)
class Completion:
    """Public choices in Hug's shell manifest. None denotes a switch."""

    flags: dict[str, list[str] | None]
    positional: list[list[str]]

    def __post_init__(self):
        def choices(words):
            return isinstance(words, list) and all(
                isinstance(word, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", word)
                for word in words
            )

        if (
            not isinstance(self.flags, dict)
            or not isinstance(self.positional, list)
            or not all(choices(words) for words in self.positional)
            or not all(
                isinstance(key, str)
                and re.fullmatch(r"--[a-z][a-z0-9-]*|-[A-Za-z]", key)
                and (values is None or choices(values))
                for key, values in self.flags.items()
            )
        ):
            raise ValueError("Expected inert command flags and positional choices")


@dataclass(frozen=True)
class Hook:
    distribution: str
    kind: Kind
    name: str
    target: str
    description: str = ""
    completion: Completion | None = None

    def load(self):
        module, name = self.target.split(":")
        return getattr(import_module(module), name)


def _normalize(name):
    return re.sub("[-_.]+", "-", name).lower()


def _settings():
    path = Path("pyproject.toml")
    config = tomllib.loads(path.read_text("utf8")) if path.is_file() else {}
    for key in ("tool", "hug", "extensions"):
        config = config.get(key, {})
        if not isinstance(config, dict):
            raise ValueError("Expected [tool.hug.extensions] to be a table")  # noqa: TRY004 - invalid TOML value in a user file

    def names(key):
        items = config.get(key, [])
        if not isinstance(items, list) or not all(
            isinstance(i, str)
            and re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?", i)
            for i in items
        ):
            raise ValueError(f"Expected a list of distributions for {key}")
        return {_normalize(name) for name in items}

    return names("enabled"), names("disabled")


def _installed_file(dist, path: str) -> Path:
    location = dist.locate_file(path)
    if path not in map(str, dist.files or ()):
        # A PEP 660 install records its source directory instead of package files.
        from urllib.parse import unquote, urlsplit

        origin = json.loads(dist.read_text("direct_url.json") or "{}")
        url = urlsplit(origin.get("url", ""))
        if (
            origin.get("dir_info", {}).get("editable") is not True
            or url.scheme != "file"
            or url.netloc
        ):
            raise ValueError(f"{dist.name} missing {path}")
        location = Path(unquote(url.path)) / path
        if not location.is_file():
            location = Path(unquote(url.path)) / "src" / path
    return Path(location)


def hook_source(hook: Hook) -> Path:
    """Locate a wheel-owned Python source without executing the package loader."""
    from importlib import metadata

    module = hook.target.split(":")[0]
    package = module.split(".")[0]
    if not all(part.isidentifier() for part in module.split(".")):
        raise ValueError("Expected a dotted Python module")
    dist = metadata.distribution(hook.distribution)
    base = module.replace(".", "/")
    paths = [base + "/__init__.py"]
    if module != package:
        paths.append(base + ".py")
    candidates = []
    for name in paths:
        try:
            source = _installed_file(dist, name)
        except ValueError:
            continue
        if source.is_file() and not source.is_symlink():
            candidates.append(source.resolve())
    if len(candidates) != 1:
        raise ValueError(f"Expected one installed Python source for {hook.target}")
    return candidates[0]


@contextmanager
def _source_limits(distribution: str):
    try:
        yield
    except SyntaxError as error:
        line = f" at line {error.lineno}" if error.lineno else ""
        raise ValueError(f"{distribution}: invalid Python source{line}") from None
    except (MemoryError, RecursionError):
        raise ValueError(
            f"{distribution}: source too complex for static inspection"
        ) from None


def check_target(hook: Hook) -> bool:
    """Check source ownership and binding without importing the target.

    Return False for re-exports and dynamic attributes awaiting runtime checks.
    """
    import symtable

    path = hook_source(hook)
    attr = hook.target.split(":")[1]
    source = path.read_bytes()
    with _source_limits(hook.distribution):
        tree = ast.parse(source, filename=str(path))
        symbols = symtable.symtable(ast.unparse(tree), str(path), "exec")
    if attr in symbols.get_identifiers():
        binding = symbols.lookup(attr)
        if binding.is_assigned() or binding.is_namespace():
            return True
        if binding.is_imported():
            return False
    if "__getattr__" in symbols.get_identifiers() or any(
        isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names)
        for node in tree.body
    ):
        return False
    raise ValueError(f"{hook.distribution}: missing target {hook.target}")


def select(
    kind: Kind, distribution: str, names: tuple[str, ...] = ()
) -> tuple[Hook, ...]:
    """Select declarative hooks by distribution and optional public names."""
    if len(set(names)) != len(names):
        raise ValueError("Select each hook once")
    available = {
        hook.name: hook
        for hook in inventory()[0]
        if hook.kind == kind
        and _normalize(hook.distribution) == _normalize(distribution)
    }
    if not available:
        raise ValueError(
            f"No {kind} hooks for {distribution}. Run hug extensions check and inspect the installed package."
        )
    missing = set(names) - available.keys()
    if missing:
        raise ValueError(f"Unknown {kind} hooks: {', '.join(sorted(missing))}")
    return tuple(available[name] for name in (names or sorted(available)))


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate extension metadata field")
    return fields


def _read(ep):
    dist = ep.dist
    package = ep.value
    if (
        not package.isidentifier()
        or keyword.iskeyword(package)
        or _normalize(ep.name) != _normalize(dist.name)
    ):
        raise ValueError(f"Invalid extension identity for {dist.name}")
    path = f"{package}/hug-extension.json"
    location = _installed_file(dist, path)
    try:
        data = json.loads(location.read_bytes(), object_pairs_hook=_unique_fields)
    except RecursionError:
        raise ValueError("Extension metadata too deeply nested") from None
    if (
        not isinstance(data, dict)
        or set(data) != {"api", "hooks"}
        or not isinstance(data["hooks"], list)
    ):
        raise ValueError(f"Malformed extension {dist.name}")
    interval = data["api"]
    if (
        not isinstance(interval, list)
        or len(interval) != 2
        or not all(type(x) is int for x in interval)
        or not 1 <= interval[0] <= interval[1]
    ):
        raise ValueError(f"{dist.name} has an invalid extension API interval")
    if interval[0] > API or interval[1] < MIN_API:
        raise ValueError(
            f"{dist.name} requires hug.extensions {interval[0]}–{interval[1]}, "
            f"incompatible with this host ({MIN_API}–{API}). Install matching wheels."
        )
    for item in data["hooks"]:
        if (
            not isinstance(item, dict)
            or not {"name", "target", "kind"}
            <= item.keys()
            <= {"name", "target", "kind", "description", "completion"}
            or not all(isinstance(v, str) for k, v in item.items() if k != "completion")
        ):
            raise ValueError(f"Malformed hook in {dist.name}")
        kind = Kind(item["kind"])
        completion = None
        if "completion" in item:
            hints = item["completion"]
            if (
                kind not in (Kind.COMMAND, Kind.GROUP)
                or not isinstance(hints, dict)
                or set(hints) != {"flags", "positional"}
            ):
                raise ValueError(f"Malformed command completion in {dist.name}")
            completion = Completion(**hints)
        hook = Hook(
            dist.name,
            kind,
            item["name"],
            item["target"],
            item.get("description", ""),
            completion,
        )
        if (
            not re.fullmatch(
                r"[A-Z][a-zA-Z0-9]*" if kind == Kind.TRANSPORT else r"[a-z][a-z0-9_]*",
                hook.name,
            )
            or keyword.iskeyword(hook.name)
            or any(keyword.iskeyword(part) for part in re.split(r"[.:]", hook.target))
            or not re.fullmatch(
                package + r"(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", hook.target
            )
        ):
            raise ValueError(f"Invalid hook in {dist.name}")
        yield hook


def namespace(kind):
    if kind in (Kind.COMMAND, Kind.GROUP):
        return "command"
    if kind in (Kind.FUNCTION, Kind.DECORATOR, Kind.TYPE):
        return "alias"
    return kind.value


def inventory(*, include_disabled=False):
    """Return valid contributions and separate diagnostics without imports."""
    try:
        enabled, disabled = _settings()
    except (OSError, ValueError, AttributeError) as exc:
        return (), [f"Invalid extension configuration: {exc}"]
    hooks, issues, _, found = _catalog(set() if include_disabled else disabled)
    if missing := enabled - disabled - found.keys():
        issues.append("Missing extension. Run pip install " + " ".join(sorted(missing)))
    return tuple(hooks.values()), issues


def _reserved_aliases():
    hug = sys.modules["hug"]
    return (
        set(vars(hug))
        | set(hug.__all__)
        | {p.stem for folder in hug.__path__ for p in Path(folder).iterdir()}
    )


def _catalog(disabled):
    """Keep conflicts visible to scaffold validation even after suppressing hooks."""
    from importlib import metadata

    found = {}
    hooks = {}
    issues = []
    conflicts = set()
    reserved = _reserved_aliases()
    for ep in metadata.entry_points(group="hug.extensions"):
        dist = _normalize(ep.name)
        if dist in disabled:
            continue
        found.setdefault(dist, set()).add(ep.value)
        try:
            contributions = list(_read(ep))
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            issues.append(f"{dist}: {exc}")
            continue
        for hook in contributions:
            space = namespace(hook.kind)
            key = (space, hook.name)
            if (
                key in hooks
                or key in conflicts
                or (space == "alias" and hook.name in reserved)
                or (space == "command" and hook.name in _COMMANDS)
                or (
                    space == "transport"
                    and hook.name
                    in vars(sys.modules.get("hug.use") or import_module("hug.use"))
                )
            ):
                conflicts.add(key)
                hooks.pop(key, None)
                issues.append(f"Reserved or duplicate {space} {hook.name} in {ep.name}")
            else:
                hooks[key] = hook
    return hooks, issues, conflicts, found


def discover(*, include_disabled=False) -> tuple[Hook, ...]:
    hooks, issues = inventory(include_disabled=include_disabled)
    if issues:
        raise ValueError("\n".join(issues))
    return hooks


def resolve(kind: Kind, name: str):
    """Deliberate selection of a public hook."""
    hooks, issues = inventory()
    for hook in hooks:
        if hook.kind == kind and hook.name == name:
            return hook.load()
    raise LookupError(
        f"No enabled {kind} named {name}. Check hug extensions list. "
        + " ".join(issues)
    )


def alias(name):
    if not name.startswith("_"):
        hooks, issues = inventory()
        for hook in hooks:
            if namespace(hook.kind) == "alias" and hook.name == name:
                return hook.load()
        if issues:
            raise AttributeError(f"No hug.{name}. " + "\n".join(issues))
    raise AttributeError(
        f"No hug.{name}. Check [tool.hug.extensions].disabled in pyproject.toml "
        "and run hug extensions list to verify the installation."
    )


@dataclass(frozen=True, slots=True)
class Widget:
    """A read-only presentation of application-projected values."""

    distribution: str
    name: str
    fallback: str
    values: dict[str, object]

    def __post_init__(self):
        if (
            not all(
                type(s) is str and s.strip()
                for s in (self.distribution, self.name, self.fallback)
            )
            or type(self.values) is not dict
            or not all(
                type(key) is str and key.isidentifier() and not key.startswith("_")
                for key in self.values
            )
        ):
            raise ValueError(
                "Supply a distribution, widget name, text fallback and public values"
            )

    def _render(self, host):
        from ._components import flatten
        from ._effects import reading

        if host not in ("flutter", "tui"):
            return ("text", self.fallback)
        hook = next(
            (
                item
                for item in inventory()[0]
                if item.kind == host
                and item.name == self.name
                and _normalize(item.distribution) == _normalize(self.distribution)
            ),
            None,
        )
        if hook is None:
            return ("text", self.fallback)

        def validate(node):
            if node[0] in ("column", "row"):
                for child in node[1]:
                    validate(child)
            elif node[0] not in ("heading", "text"):
                raise ValueError(
                    "Widgets can only display text, headings, rows and columns"
                )

        with reading():
            node = flatten(hook.load()(**self.values))
            validate(node)
            return node


@dataclass(frozen=True)
class Progress:
    fraction: float
    message: str


_sink: ContextVar[Callable[[Progress], None] | None] = ContextVar(
    "progress", default=None
)
_cancel: ContextVar[Callable[[], bool]] = ContextVar("cancel", default=lambda: False)


@contextmanager
def execution(
    report: Callable[[Progress], None], cancelled: Callable[[], bool] = lambda: False
):
    sink = _sink.set(report)
    cancel = _cancel.set(cancelled)
    try:
        yield
    finally:
        _cancel.reset(cancel)
        _sink.reset(sink)


def check_cancelled():
    if _cancel.get()():
        raise CancelledError()


def progress(value, message=""):
    """Emit a fraction or count completed items. Unsized inputs finish at exhaustion."""
    check_cancelled()
    fraction = isinstance(value, (float, int))
    if not isinstance(message, str) or (fraction and not 0 <= value <= 1):
        raise ValueError("Expected a fraction in [0, 1] and text")
    if fraction:
        if sink := _sink.get():
            sink(Progress(float(value), message))
        return

    def iterate() -> Iterator:
        check_cancelled()
        total = len(value) if hasattr(value, "__len__") else None
        check_cancelled()
        source = iter(value)
        completed = 0
        while True:
            # Advancing a lazy source may start work before it yields an item.
            check_cancelled()
            try:
                item = next(source)
            except StopIteration:
                check_cancelled()
                if not total:
                    progress(1, message)
                return
            check_cancelled()
            yield item
            if total:
                completed += 1
                progress(completed / total, message)

    return iterate()


@contextmanager
def observe_effects(report):
    """Observe receipts without changing approval, handlers or declared bounds."""
    from ._effects import _audits, _bind

    with _bind(_audits, (*_audits.get(), report)):
        yield


def load_application(path: Path):
    """Import an explicitly trusted application using Hug's normal loader."""
    from ._worker import _load

    return _load(path.resolve())


def bind_inputs(
    function: Callable, values: tuple[object, ...]
) -> tuple[tuple[object, ...], dict[str, object]]:
    """Bind ordered adapter inputs without running a loader or handler.

    Ordinary calls retain positional binding. Composed calls carry the
    expanded public field names through to invoke(), including across a
    process boundary. Conversion and policy checks still run at invocation.
    """
    from inspect import BoundArguments

    from ._local_calls import directive_hint, raw
    from ._signatures import signature

    sig = signature(raw(function))
    if hasattr(sig, "plan"):
        names = tuple(sig.parameters)
        if any(name.startswith("_") for name in names):
            raise PermissionError("Use the registered adapter for private providers.")
        if len(values) > len(names):
            raise TypeError("Too many inputs for the composed signature")
        named = dict(zip(names, values))
        sig.bind(**named)
        return (), named
    public = sig.replace(
        parameters=[
            p
            for p in sig.parameters.values()
            if not getattr(directive_hint(p), "directive", False)
        ]
    )
    bound = public.bind(*values)
    if any(name.startswith("_") for name in bound.arguments):
        raise PermissionError("Private inputs cannot be supplied by an adapter.")
    # Restore the original slots. Fields after an omitted directive must
    # travel by name so a caller's value cannot occupy the directive slot.
    call = BoundArguments(sig, bound.arguments)
    return call.args, call.kwargs


def _policy_target(function):
    """Check the operation that hug.call will actually dispatch."""
    from functools import partial

    from ._local_calls import raw
    from ._surfaces import check_policy

    while isinstance(function, partial):
        function = function.func
    fn = raw(function)
    check_policy(sys.modules[fn.__module__], fn, None)
    return fn


def invoke(function, /, *args, **kwargs):
    """Run a trusted local binding, refusing unsatisfied adapter policy."""
    import inspect

    from ._local_calls import call, strict_invocation

    _policy_target(function)
    with strict_invocation():
        result = call(function, *args, **kwargs)
    if not inspect.isawaitable(result):
        return result

    async def complete():
        with strict_invocation():
            return await result

    return complete()


def aliases():
    """Editor names without importing contribution modules."""
    return {h.name: h.target for h in inventory()[0] if namespace(h.kind) == "alias"}


@contextmanager
def before_effect(guard):
    """Fence an authorized managed operation immediately before dispatch."""
    from ._effects import _before_dispatch, _bind

    with _bind(_before_dispatch, (*_before_dispatch.get(), guard)):
        yield


def documentation(distribution: str) -> dict[str, str]:
    """Read declared documentation from literal function docstrings only."""
    pages = {}
    for hook in select(Kind.DOCS, distribution):
        path = hook_source(hook)
        attr = hook.target.split(":")[1]
        with _source_limits(hook.distribution):
            tree = ast.parse(path.read_bytes(), filename=str(path))
        matches = [
            node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == attr
        ]
        if len(matches) != 1 or not (doc := ast.get_docstring(matches[0])):
            raise ValueError(f"Expected a documented function at {hook.target}")
        pages[hook.name] = doc
    return pages


def inspect_source(path: Path, distribution: str):
    """Project literal decorators and direct type references, omitting values."""
    hooks = [
        h
        for h in inventory()[0]
        if _normalize(h.distribution) == _normalize(distribution)
    ]
    selected = {h.name for h in hooks if h.kind == Kind.DECORATOR}
    qualified = {
        h.target.replace(":", "."): h.name for h in hooks if h.kind == Kind.DECORATOR
    }
    types = {}
    for hook in hooks:
        if hook.kind == Kind.TYPE:
            types[f"hug.{hook.name}"] = hook.name
            types[hook.target.replace(":", ".")] = hook.name
    protocols = {
        h.target.split(":")[0].split(".")[0]: h.name
        for h in hooks
        if h.kind == Kind.PROTOCOL
    }
    families = set(protocols.values())
    protocols.update({"hug." + name: name for name in families})
    protocols.update(
        {target: name for target, name in qualified.items() if name in families}
    )
    groups = {}
    notes = {h.target: h.description for h in hooks if h.kind == Kind.INSPECT}
    explanations = {
        h.name: notes[h.target]
        for h in hooks
        if h.kind == Kind.DECORATOR and h.target in notes
    }
    with _source_limits(distribution):
        tree = ast.parse(path.read_bytes(), filename=str(path))
    imports: dict[str, str] = {}

    def literal_name(node, default):
        if node is None:
            return default
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.isidentifier()
        ):
            return node.value
        return None

    def target_of(expr):
        parts = []
        while isinstance(expr, ast.Attribute):
            parts.append(expr.attr)
            expr = expr.value
        if not isinstance(expr, ast.Name):
            return None
        return ".".join([imports.get(expr.id, expr.id), *reversed(parts)])

    for node in tree.body:
        if isinstance(node, ast.Import):
            for entry in node.names:
                root = entry.name.split(".")[0]
                imports[entry.asname or root] = entry.name if entry.asname else root
        elif isinstance(node, ast.ImportFrom):
            # Keep relative imports distinct even when they shadow a public alias.
            prefix = "." * node.level + (f"{node.module}." if node.module else "")
            for entry in node.names:
                imports[entry.asname or entry.name] = prefix + entry.name
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            owner, _, method = (target_of(node.value.func) or "").rpartition(".")
            if method == "group" and owner in protocols:
                for dest in node.targets:
                    if isinstance(dest, ast.Name):
                        prefix = (
                            node.value.args[0]
                            if node.value.args
                            else next(
                                (
                                    kw.value
                                    for kw in node.value.keywords
                                    if kw.arg == "prefix"
                                ),
                                None,
                            )
                        )
                        groups[dest.id] = (protocols[owner], literal_name(prefix, ""))
        elif isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ) and not node.name.startswith("_"):
            markers = []
            for call in node.decorator_list:
                if not isinstance(call, ast.Call):
                    continue
                target = target_of(call.func)
                if not target:
                    continue
                name = (
                    target.removeprefix("hug.")
                    if target.startswith("hug.")
                    else qualified.get(target)
                )
                owner, _, member = target.rpartition(".")
                family, prefix = groups.get(owner, (protocols.get(owner), ""))
                details = {}
                if family:
                    name = family
                    details["member"] = member
                    alias = next(
                        (kw.value for kw in call.keywords if kw.arg == "name"), None
                    )
                    public = literal_name(alias, node.name)
                    if (
                        public
                        and prefix is not None
                        and not any(kw.arg is None for kw in call.keywords)
                    ):
                        details["public"] = prefix + public
                if name in selected:
                    markers.append(
                        {
                            "name": name,
                            "line": call.lineno,
                            **details,
                            **(
                                {"description": explanations[name]}
                                if name in explanations
                                else {}
                            ),
                            "references": [
                                a.id for a in call.args if isinstance(a, ast.Name)
                            ],
                            "options": [k.arg for k in call.keywords if k.arg],
                        }
                    )
            args = node.args
            annotations = [
                (arg.arg, arg.annotation)
                for arg in (
                    *args.posonlyargs,
                    *args.args,
                    args.vararg,
                    *args.kwonlyargs,
                    args.kwarg,
                )
                if arg is not None
            ]
            annotations.append(("return", node.returns))
            references = [
                {"name": types[target], "field": field, "line": annotation.lineno}
                for field, annotation in annotations
                if annotation is not None and (target := target_of(annotation)) in types
            ]
            if markers or references:
                yield {
                    "function": node.name,
                    "line": node.lineno,
                    "decorators": markers,
                    **({"types": references} if references else {}),
                }


def implicit_functions(module):
    """Reconcile public source definitions with trusted functions for local use."""
    from ._surfaces import resolve, review

    plan = review(Path(module.__file__).resolve(), "run")
    if plan.mode != "inferred" or not plan.entries:
        return ()
    return tuple(fn for fn, _ in resolve(module, plan))


@dataclass(frozen=True)
class ProjectCall:
    """One named call in an extension command's project plan."""

    name: str
    function: str
    args: tuple[object, ...]
    depends: tuple[str, ...]

    def preview(self) -> dict:
        return {
            "name": self.name,
            "function": self.function,
            "arguments": len(self.args),
            "depends": self.depends,
        }


def project_plan(
    command: str, name: str, *, root: Path = Path(".")
) -> tuple[ProjectCall, ...]:
    """Read a dependency-ordered plan without loading handlers or expanding values."""
    path = root / "pyproject.toml"
    data = tomllib.loads(path.read_text("utf8")) if path.is_file() else {}
    for part in ("tool", "hug", "commands", command):
        data = data.get(part, {})
        if not isinstance(data, dict):
            raise ValueError(f"Expected a table for {part}")  # noqa: TRY004 - malformed TOML value
    plan: dict[str, ProjectCall] = {}
    visiting: set[str] = set()

    def public(value):
        return (
            isinstance(value, str)
            and value.isidentifier()
            and not value.startswith("_")
        )

    def visit(key):
        if key in visiting:
            raise ValueError(f"Cyclic project dependency at {key}")
        if key in plan:
            return
        if not public(key) or key not in data:
            raise ValueError(
                f"Unknown project call @{key} in [tool.hug.commands.{command}]"
            )
        spec = data[key]
        if not isinstance(spec, dict) or set(spec) - {"function", "args", "depends"}:
            raise ValueError(f"Expected function, args and depends for @{key}")
        fn = spec.get("function", key)
        args = spec.get("args", [])
        parents = spec.get("depends", [])
        if (
            not public(fn)
            or not isinstance(args, list)
            or not isinstance(parents, list)
            or not all(public(p) for p in parents)
            or len(set(parents)) != len(parents)
        ):
            raise ValueError(f"Invalid project call @{key}")
        try:
            json.dumps(args, allow_nan=False)
        except (ValueError, TypeError):
            raise ValueError(f"Use JSON-compatible arguments for @{key}") from None
        visiting.add(key)
        for parent in parents:
            visit(parent)
        visiting.remove(key)
        plan[key] = ProjectCall(key, fn, tuple(args), tuple(parents))

    visit(name)
    return tuple(plan.values())


def interface_signature(function):
    """Resolve stubs and composed public inputs without invoking a loader."""
    from ._signatures import signature

    return signature(function)


def record_fields(record):
    """Declared public fields only. Never evaluate private annotations."""
    from hug._record import _plain_fields

    from ._projection import _public_hints

    hints = dict(_public_hints(record, record.__name__, None))
    _plain_fields(record, hints)
    return hints


def field_reader(record):
    """Compile a public projection once, checking every live value statically."""
    from hug._record import _read

    public = record_fields(record)

    def read(value, name):
        if type(value) is not record or name not in public:
            raise ValueError("Expected a declared public field on the selected record")
        return _read(value, name, name)

    return read


def read_field(value, name):
    return field_reader(type(value))(value, name)


def declared_effects(function):
    from ._effects import describe

    return describe(function)


def application_sources(target):
    """Return paths, project namespaces and deferred trusted imports."""
    from functools import partial
    from types import SimpleNamespace

    from ._project import Project

    path = Path(target)
    if path.is_file():
        yield path, (), partial(load_application, path)
        return
    project = Project(
        SimpleNamespace(root=path, exclude=[], depth=None, tool=[], explicit=False), ()
    )
    for file, parts in project.inventory["modules"].items():
        yield project.root / file, tuple(parts), partial(project.load, file)


@dataclass
class _RequestScope:
    request: object
    resources: AsyncExitStack
    lock: AbstractAsyncContextManager
    values: dict = field(default_factory=dict)


_request = ContextVar("extension request", default=None)


@asynccontextmanager
async def protocol_request(authorization=None, *, read_only=True):
    """Share request providers across concurrent calls within one operation."""
    import asyncio

    from ._effects import reading
    from ._providers import Request

    with reading() if read_only else nullcontext():
        async with AsyncExitStack() as stack:
            state = _RequestScope(Request(authorization), stack, asyncio.Lock())
            token = _request.set(state)
            try:
                yield
            finally:
                _request.reset(token)


def _shared(step):
    return getattr(step.function, "__hug_provider__", ("invocation",))[0] == "request"


@asynccontextmanager
async def invocation(
    function, values, *, provide=None, authorization=None, read_only=True
):
    """Hold private dependencies and effect bounds through stream consumption."""
    import asyncio
    import inspect
    from types import SimpleNamespace

    from ._effects import reading
    from ._local_calls import protocol_projection
    from ._providers import Request, plan

    fn = _policy_target(function)
    providers = provide or {}
    if any(not key.startswith("_") for key in providers) or any(
        k.startswith("_") for k in values
    ):
        raise ValueError("Supply private inputs through provide= only")
    bridge = SimpleNamespace()
    roots, blocking, asynchronous = plan(providers, bridge, async_route=True)
    if getattr(bridge, "application_providers", None):
        raise ValueError("Use request or invocation providers for this adapter")
    acquired = {}
    scope = _request.get()
    request = scope.request if scope else Request(authorization)
    if scope and authorization is not None and request.authorization != authorization:
        raise PermissionError("Cannot change principal within a request")
    with reading() if read_only else nullcontext():
        async with AsyncExitStack() as resources:
            for step in (*blocking, *asynchronous):
                shared = scope and _shared(step)
                if shared and not all(
                    _shared(dep) for dep in step.dependencies.values()
                ):
                    raise ValueError(
                        "Request providers need request-scoped dependencies"
                    )
                async with scope.lock if shared else nullcontext():
                    key = id(step.function)
                    if shared and key in scope.values:
                        acquired[step] = scope.values[key]
                        continue
                    stack = scope.resources if shared else resources
                    if step.asynchronous:
                        await step.acquire_async(stack, acquired, request)
                    else:
                        step.acquire(stack, acquired, request)
                    if asyncio.current_task().cancelling():
                        raise asyncio.CancelledError
                    if shared:
                        scope.values[key] = acquired[step]
            private = {key: acquired[step] for key, step in roots.items()}
            with protocol_projection(fn, private):
                value = invoke(function, **values, **private)
                if inspect.isawaitable(value):
                    value = await value
            if hasattr(value, "aclose"):
                resources.push_async_callback(value.aclose)
            yield value


def _numeric_expression(node, params):
    """Allow scalar arithmetic only. Calls and attribute reads need a decision."""
    if isinstance(node, ast.Name):
        hint = params.get(node.id)
        return isinstance(hint, ast.Name) and hint.id in ("int", "float")
    if isinstance(node, ast.Constant):
        return type(node.value) in (int, float)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _numeric_expression(node.operand, params)
    return (
        isinstance(node, ast.BinOp)
        and isinstance(
            node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)
        )
        and _numeric_expression(node.left, params)
        and _numeric_expression(node.right, params)
    )


def interface_review(path):
    """Conservative import-free candidates. Unknown effects need classification."""
    from ._surfaces import scan, select

    source = scan(Path(path).resolve())
    plan = select(source, "run")
    if plan.mode != "inferred":
        return {}
    result = {}
    for entry in plan.entries:
        node = source.functions[entry.source]
        result[entry.source] = "unknown"
        body = node.body
        if ast.get_docstring(node, clean=False) is not None:
            body = body[1:]
        if node.decorator_list or len(body) != 1 or not isinstance(body[0], ast.Return):
            continue
        value = body[0].value
        params = {p.arg: p.annotation for p in (*node.args.args, *node.args.kwonlyargs)}
        if (
            isinstance(value, ast.Constant)
            or (isinstance(value, ast.Name) and value.id in params)
            or _numeric_expression(value, params)
        ):
            result[entry.source] = "read"
    return result


def http_application(target, modules):
    """Reconcile explicit REST registrations alongside a protocol mount."""
    from types import ModuleType, SimpleNamespace

    from ._project import Project

    path = Path(target)
    if path.is_file():
        return modules[0]
    project = Project(
        SimpleNamespace(root=path, exclude=[], depth=None, tool=[], explicit=True),
        ("serve",),
    )
    if not any(plans["serve"].entries for plans in project.plans.values()):
        return ModuleType("protocol_application")
    return project.bind("serve")[0]
