"""Import-free file review and reconciliation with trusted registrations."""

import ast
import inspect
import json
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

from ._effects import original
from ._lifespan import registered
from ._providers import is_provider
from ._registry import (
    _HTTP,
    _METHODS,
    Registration,
    bindings,
    declarations,
    protected,
    runs_alone,
)

SURFACES = {
    "run": "cli",
    "serve": "get",
    "ui": "ui",
    "web": "web",
    "tui": "tui",
    "mcp": "mcp",
}
LOCAL = {"desktop": "ui", "web": "web", "tui": "tui", "mcp": "mcp", "cli": "run"}


@dataclass(frozen=True)
class Entry:
    kind: str
    name: str
    source: str
    line: int
    aliases: tuple = ()
    origin: str | None = None
    operation_id: str | None = None


@dataclass
class Plan:
    path: Path
    surface: str
    mode: str
    entries: list[Entry]
    excluded: dict[str, str]
    incomplete: bool
    exports: list[str] | None
    composed: bool
    reviews: dict
    narrowed: bool = False
    notes: dict | None = None
    script: object | None = None
    script_hint: str = ""

    def require_entries(self):
        if not self.entries and not (
            self.composed and self.surface in ("serve", "run")
        ):
            raise ValueError(
                f"No {self.surface} entries. Register @hug.{SURFACES[self.surface]}() or check __all__ and --explicit."
                + (
                    f" Script mode unavailable. {self.script_hint}"
                    if self.script_hint
                    else ""
                )
            )

    def show(self):
        print(
            f"{self.surface} {self.mode}"
            + (" (incomplete, verify at runtime)" if self.incomplete else "")
        )
        if self.script:
            print(
                "  No inputs → stdout as text. Adding a function selects function mode."
            )
        for e in self.entries:
            print(f"  {e.kind} {e.name} <- {self.path.name}:{e.source} (line {e.line})")
            for note in (self.notes or {}).get(e.source, ()):
                print("    " + note)
            if review := self.reviews.get(e.source):
                print("    " + describe_composition(review))
        for name, reason in self.excluded.items():
            print(f"  excluded {name} — {reason}")
        if self.composed and self.surface in ("serve", "run"):
            print("  Imported group membership requires runtime inspection.")
        elif not self.entries:
            print(
                f"  No {self.surface} entries. Register @hug.{SURFACES[self.surface]}()."
            )

    def narrow(self, names):
        if names:
            if len(set(names)) != len(names):
                raise ValueError("Select each tool once.")
            by_name = {e.name: e for e in self.entries}
            for name in names:
                if name not in by_name:
                    raise ValueError(
                        f"{name!r} is not selected for {self.surface}. Check hug inspect {self.path.name}."
                    )
            self.excluded.update(
                {
                    e.source: "not selected by --tool"
                    for e in self.entries
                    if e.name not in names
                }
            )
            self.entries = [by_name[n] for n in names]
            self.narrowed = True
        return self


def literal(node, default=None):
    if node is None:
        return default
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return None


@dataclass
class Source:
    path: Path
    functions: dict
    imports: dict
    blocked: dict
    entries: list[Entry]
    exports: list[str] | None
    incomplete: bool
    composed: bool
    groups: dict
    reviews: dict
    managed: frozenset = frozenset()
    names: dict = field(default_factory=dict)


def _qualified(expr, aliases):
    root, _, tail = ast.unparse(expr).partition(".")
    return aliases.get(root, root) + ("." + tail if tail else "")


def scan(path, *, tree=None, imported=None):
    """Read the file once, recording unpublished handlers before selection."""
    tree = tree or ast.parse(path.read_bytes(), filename=str(path))
    functions = {}
    groups = {}
    mounts = {}
    includes = []
    factories = []
    composed = False
    imports = {}
    managed = set()
    decorators = None
    blocked = {}
    entries = []
    exports = None
    incomplete = False
    aliases = {}
    for node in tree.body:
        value = getattr(node, "value", None)
        if (
            isinstance(value, ast.Call)
            and _qualified(value.func, aliases) == "hug.CLI.publish"
        ):
            if not value.args or value.keywords:
                raise ValueError("Publish previously defined local functions by name.")
            for arg in value.args:
                if not isinstance(arg, ast.Name) or arg.id not in functions:
                    raise ValueError(
                        "Publish previously defined local functions by name."
                    )
                fn = functions[arg.id]
                blocked[arg.id] = "Hug declaration"
                entries.append(
                    Entry("cli", arg.id, arg.id, (fn.decorator_list or [fn])[0].lineno)
                )
            continue
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Call):
            arg = (
                value.args[0]
                if len(value.args) == 1
                else next(
                    (k.value for k in value.keywords if k.arg == "function"), None
                )
            )
            if isinstance(arg, ast.Name):
                factories.append((arg.id, value.func))
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                name = a.asname or a.name.split(".")[0]
                imports[name] = "imported"
                aliases[name] = (
                    f"{node.module}.{a.name}"
                    if isinstance(node, ast.ImportFrom)
                    else a.name
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Typing overloads describe the following implementation, never
            # separate callable targets. Resolve only known typing imports.
            if any(
                aliases.get(d.id) in ("typing.overload", "typing_extensions.overload")
                if isinstance(d, ast.Name)
                else isinstance(d, ast.Attribute)
                and d.attr == "overload"
                and isinstance(d.value, ast.Name)
                and aliases.get(d.value.id) in ("typing", "typing_extensions")
                for d in node.decorator_list
            ):
                continue
            if node.name in functions:
                raise ValueError(
                    f"Duplicate definition {node.name}. Keep one local definition."
                )
            functions[node.name] = node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if not isinstance(target, ast.Name):
                    incomplete = True
                    continue
                if target.id in functions:
                    incomplete = True
                if target.id == "__all__":
                    value = literal(node.value)
                    if (
                        exports is not None
                        or not isinstance(value, (list, tuple))
                        or not all(isinstance(x, str) for x in value)
                    ):
                        incomplete = True
                        exports = []
                    else:
                        exports = list(value)
                if isinstance(node.value, ast.Call):
                    call = node.value
                    constructor = _qualified(call.func, aliases)
                    if constructor == "hug.commands" or constructor.split(".")[-1] in (
                        "Group",
                        "CLI",
                    ):
                        opts = {k.arg: literal(k.value) for k in call.keywords}
                        groups[target.id] = (
                            literal(call.args[0])
                            if call.args
                            else opts.get("name", ""),
                            opts.get("prefix", ""),
                        )
                    else:
                        incomplete = True
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if ast.unparse(call.func).split(".")[-1] == "mount" and call.args:
                mounts[ast.unparse(call.args[0])] = {
                    k.arg: literal(k.value) for k in call.keywords
                }
                if ast.unparse(call.args[0]) not in groups and imported is None:
                    incomplete = True
                    composed = True
            elif (
                isinstance(call.func, ast.Attribute)
                and call.func.attr == "include"
                and call.args
            ):
                includes.append(
                    (
                        ast.unparse(call.func.value),
                        ast.unparse(call.args[0]),
                        {k.arg: literal(k.value) for k in call.keywords},
                    )
                )
            elif (
                isinstance(call.func, ast.Attribute)
                and call.func.attr in ("cli", "callback")
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id in groups
                and call.args
                and not call.keywords
                and all(isinstance(arg, ast.Name) for arg in call.args)
            ):
                if call.func.attr == "callback":
                    # The callback pass also follows simple aliases.
                    if len(call.args) != 1:
                        incomplete = True
                    continue
                # A literal batch is equivalent to a sequence of @group.cli()
                # registrations. Reuse the same origin and mount checks.
                factory = ast.copy_location(
                    ast.Call(func=call.func, args=[], keywords=[]), call
                )
                factories.extend((arg.id, factory) for arg in call.args)
            elif isinstance(call.func, ast.Call):
                pass
            else:
                incomplete = True
        elif not isinstance(node, (ast.Expr, ast.ClassDef)):
            incomplete = True

    _callbacks(tree, functions, blocked, aliases, groups)
    reviews = {}
    if any(
        isinstance(d, ast.Call) and ast.unparse(d.func) == "hug.inject"
        for f in functions.values()
        for d in f.decorator_list
    ):
        from . import _native

        reviews = json.loads(
            _native.composition_review(path, path.read_text(encoding="utf-8"))
        )
        incomplete |= any(c["unresolved"] for c in reviews.values())

    declarations = [
        (name, d) for name, node in functions.items() for d in node.decorator_list
    ]
    grouped = {group: [] for group in groups}
    for name, decorator in declarations + factories:
        node = functions.get(name)
        if node is None and name not in imports:
            incomplete = True
            continue
        call = decorator if isinstance(decorator, ast.Call) else None
        qualified = _qualified(call.func if call else decorator, aliases)
        if qualified == "hug.ui.page":
            qualified = "hug.page"
        owner, _, kind = qualified.rpartition(".")
        if qualified.startswith("hug.example("):
            continue
        if owner != "hug" and owner not in groups:
            incomplete = True
            if node and decorator in node.decorator_list or kind in _METHODS:
                blocked[name] = "unresolved decorator or registration"
            continue
        if owner in groups and kind == "callback":
            # Never infer setup as an operation, even if the group was
            # already included and could no longer register this callback.
            blocked[name] = "provider or callback"
            if call:
                incomplete = True
            continue
        if qualified == "hug.effects":
            managed.add(name)
            continue
        if qualified == "hug.effect":
            blocked[name] = "managed operation"
            continue
        if qualified == "hug.inject" or qualified == "hug.managed" and name in reviews:
            continue
        if qualified in ("hug.local", "hug.managed"):
            blocked[name] = "managed local call"
            continue
        if kind in (
            "provider",
            "lifespan",
            "startup",
            "directive",
            "context_factory",
            "delete_context",
            "default_input_format",
            "default_output_format",
            "exception",
            "request_middleware",
            "response_middleware",
            "reqresp_middleware",
            "middleware_class",
            "sink",
            "not_found",
            "static",
            "extend_api",
            "type",
        ):
            blocked[name] = kind
            continue
        if kind not in _METHODS and kind != "route":
            if owner == "hug" and call:
                if decorators is None:
                    from .extensions import Kind, inventory

                    decorators = {
                        h.name for h in inventory()[0] if h.kind == Kind.DECORATOR
                    }
                if kind in decorators:
                    # Resolve still checks origin, identity, signature and policy.
                    managed.add(name)
                    continue
            if not qualified.startswith("hug.example"):
                incomplete = True
            continue
        blocked[name] = "Hug declaration"
        if not call and not (owner in groups and kind == "cli"):
            incomplete = True
            continue
        opts = {k.arg: literal(k.value) for k in call.keywords} if call else {}
        args = list(call.args) if call else []
        if kind == "stream":
            method = opts.get("method", "GET")
            if not isinstance(method, str) or method.upper() not in ("GET", "POST"):
                incomplete = True
                continue
            if method.upper() == "POST":
                kind = "stream_post"
        if kind == "route":
            kind = str(literal(args.pop(0)) if args else opts.get("method")).lower()
            if kind not in _HTTP:
                incomplete = True
                continue
        label = literal(args[0]) if args else opts.get("name", opts.get("path"))
        if label is None and (args or "name" in opts or "path" in opts):
            expr = (
                args[0]
                if args
                else next(k.value for k in call.keywords if k.arg in ("path", "name"))
            )
            if not (
                kind in _HTTP
                and "name" not in opts
                and isinstance(expr, ast.Constant)
                and expr.value is None
            ):
                incomplete = True
                continue
        if kind == "ui" and (
            label is None or isinstance(label, str) and not label.startswith("/")
        ):
            kind = "desktop"
        if label is None:
            label = "/" + name if kind in _HTTP else name
        if kind in _HTTP and isinstance(label, tuple):
            from ._registry import _route_paths

            labels = _route_paths(label)
        elif isinstance(label, str):
            labels = (label,)
        else:
            incomplete = True
            continue
        line = (node.decorator_list or [node])[0].lineno if node else decorator.lineno
        aliases_for_entry = tuple(opts.get("aliases") or ()) if kind == "cli" else ()
        if kind in _HTTP and "versions" in opts:
            from ._registry import _versions

            expr = next(kw.value for kw in call.keywords if kw.arg == "versions")
            values = opts["versions"]
            if (
                isinstance(expr, ast.Call)
                and isinstance(expr.func, ast.Name)
                and expr.func.id == "range"
                and not expr.keywords
                and 1 <= len(expr.args) <= 3
                and all(type(literal(arg)) is int for arg in expr.args)
            ):
                values = range(*(literal(arg) for arg in expr.args))
            if values is None and not (
                isinstance(expr, ast.Constant) and expr.value is None
            ):
                incomplete = True
                continue
            versions = _versions(values, route=True)
            if versions is not None:
                labels = [
                    route if v is None else f"/v{v}{route}"
                    for v in versions
                    for route in labels
                ]
        for label in labels:
            if owner in groups:
                command, prefix = groups[owner]
                if not isinstance(command, str) or not isinstance(prefix, str):
                    incomplete = True
                    continue
                # A name counts where a group is included or mounted.
                if kind != "cli":
                    label = prefix if prefix and label == "/" else prefix + label
                grouped[owner].append(
                    Entry(
                        kind,
                        label,
                        name,
                        line,
                        aliases_for_entry,
                        operation_id=opts.get("operation_id"),
                    )
                )
            else:
                entries.append(
                    Entry(
                        kind,
                        label,
                        name,
                        line,
                        aliases_for_entry,
                        operation_id=opts.get("operation_id"),
                    )
                )

    names = {}
    if imported is not None:
        for group in [*mounts, *(child for _, child, _ in includes)]:
            if group not in grouped:
                other = imported(group)
                if other is None:
                    incomplete = True
                    composed = composed or group in mounts
                else:
                    names[group], grouped[group] = other

    def selected(entries, opts):
        return [
            e for e in entries if opts.get("cli" if e.kind == "cli" else "http", True)
        ]

    def named(entry, name):
        """A command seen from around its group."""
        return replace(
            entry,
            name=" ".join(filter(None, (name, entry.name))),
            aliases=tuple(" ".join(filter(None, (name, a))) for a in entry.aliases),
        )

    names = {**{group: made[0] for group, made in groups.items()}, **names}
    resolved = {}

    def contents(group, around=()):
        """A group with the groups inside it, in whatever order they were included."""
        nonlocal incomplete, composed
        if group in around:
            raise ValueError("A group cannot include itself.")
        if group in resolved:
            return resolved[group]
        found = list(grouped.get(group, ()))
        for parent, child, opts in includes:
            if parent != group:
                continue
            prefix = groups[parent][1] if parent in groups else None
            inner = opts.get("name")
            if inner is None:
                inner = names.get(child)
            if (
                parent not in groups
                or child not in grouped
                or not all(
                    isinstance(v, str) for v in (prefix, opts.get("prefix", ""), inner)
                )
            ):
                incomplete = True
                composed = composed or parent in mounts
                continue
            base = prefix + opts.get("prefix", "")
            for entry in selected(contents(child, (*around, group)), opts):
                found.append(
                    named(entry, inner)
                    if entry.kind == "cli"
                    else replace(
                        entry,
                        name=base if base and entry.name == "/" else base + entry.name,
                    )
                )
        return resolved.setdefault(group, found)

    for group, _, _ in includes:
        if group not in groups:
            incomplete = True
            composed = composed or group in mounts
    for group in {**groups, **mounts}:
        contents(group)
    for group, opts in mounts.items():
        name = names.get(group, "")
        if not isinstance(name, str):
            incomplete = True
            continue
        entries.extend(
            named(entry, name) if entry.kind == "cli" else entry
            for entry in selected(contents(group), opts)
        )
    return Source(
        path,
        functions,
        imports,
        blocked,
        entries,
        exports,
        incomplete,
        composed,
        resolved,
        reviews,
        frozenset(managed),
        names,
    )


def _callbacks(tree, functions, blocked, aliases, groups):
    """Keep callback arguments out of inference, including simple aliases."""
    targets = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    targets[target.id] = node.value

    # Handler maps can be built inside a business function. Keep all possible
    # assignments for managed callbacks, including mutually exclusive branches.
    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            names = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value:
            names = [node.target]
        else:
            continue
        for name in names:
            if isinstance(name, ast.Subscript):
                name = name.value
            if isinstance(name, ast.Name):
                bindings.setdefault(name.id, []).append(node.value)

    def protect(value, reason="provider or callback", *, managed=False):
        pending = [value]
        seen = set()
        while pending:
            for ref in ast.walk(pending.pop()):
                if isinstance(ref, ast.Name) and ref.id not in seen:
                    seen.add(ref.id)
                    # Stronger restrictions win when a callable has multiple roles.
                    if ref.id in functions and (
                        reason == "provider or callback"
                        or blocked.get(ref.id) in (None, "refresh operation")
                    ):
                        blocked[ref.id] = reason
                    if managed:
                        pending.extend(bindings.get(ref.id, ()))
                    elif ref.id not in functions and ref.id in targets:
                        pending.append(targets[ref.id])

    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        qualified = _qualified(call.func, aliases)
        owner, _, method = qualified.rpartition(".")
        group_callback = owner in groups and method == "callback"
        components = {
            "hug.form": "function",
            "hug.table": "reader",
            "hug.refresh": "reader",
        }
        reason = (
            "refresh operation" if qualified == "hug.refresh" else "component operation"
        )
        if group_callback and call.args:
            protect(call.args[0])
        elif call.args and qualified in components:
            protect(call.args[0], reason)
        elif call.args and qualified in (
            "hug.commands",
            "hug.handle",
            "hug.action",
            "hug.button",
            "hug.require",
            "hug.ensure",
            "hug.lifespan",
        ):
            protect(call.args[0], managed=qualified == "hug.handle")
        for kw in call.keywords:
            if qualified == "hug.inject":
                protect(kw.value, "injection loader")
            elif qualified in components and (
                kw.arg == components[qualified]
                or (qualified == "hug.refresh" and kw.arg == "after")
            ):
                protect(kw.value, reason)
            elif (
                qualified == "hug.handle"
                or (group_callback and kw.arg == "function")
                or (
                    qualified == "hug.effect_policy"
                    and kw.arg in ("authorize", "audit", "revision")
                )
                or (qualified == "hug.effect" and kw.arg in ("default", "simulate"))
                or (qualified == "hug.effects" and kw.arg in ("audit", "policy"))
                or (qualified, kw.arg) == ("hug.Response", "background")
                or kw.arg
                in (
                    "provide",
                    "requires",
                    "transform",
                    "on_invalid",
                    "output_invalid",
                    "callback",
                    "output",
                    "on_success",
                    "on_change",
                    "on_submit",
                    "predicate",
                )
            ):
                protect(
                    kw.value,
                    managed=qualified
                    in ("hug.effect", "hug.effects", "hug.handle", "hug.effect_policy"),
                )


def review(path, surface, explicit=False):
    return select(scan(path), surface, explicit)


def _input_notes(node, surface, path):
    """Report source facts only. Stubs and live registrations can refine them."""
    from ._signatures import _hide_default

    args = node.args
    for arg in (args.vararg, args.kwarg):
        if arg:
            label = "Private input" if arg.arg.startswith("_") else arg.arg
            yield f"{label}: variadic inputs need review for {surface}. Use a typed wrapper with named inputs."
    positional = [*args.posonlyargs, *args.args]
    required = positional[: len(positional) - len(args.defaults)]
    required.extend(p for p, d in zip(args.kwonlyargs, args.kw_defaults) if d is None)
    for p in required:
        if p.annotation is not None:
            continue
        if (
            p.arg.startswith(("_", "hug_"))
            or _hide_default(p.arg)
            or p.arg in ("api_version", "request", "response")
        ):
            label = "Private input" if p.arg.startswith("_") else p.arg
            yield f"{label}: no public text fallback. Check the provider, annotation or private default before launch."
        elif path.with_suffix(".pyi").is_file():
            yield f"{p.arg}: unannotated. Check the adjacent stub with hug review. An incompatible declaration can prevent launch."
        else:
            yield f"{p.arg}: unannotated. Expect text unless a stub or registration supplies a type."


def select(source, surface, explicit=False):
    entries = [e for e in source.entries if LOCAL.get(e.kind, "serve") == surface]
    if surface in ("ui", "web", "tui") and not entries:
        entries = [e for e in source.entries if e.kind == "page"]
    seen = set()
    for entry in entries:
        for method in _METHODS[entry.kind]:
            if (method, entry.name) in seen:
                raise ValueError(
                    f"Duplicate {method} {entry.name}. Choose distinct names or paths."
                )
            seen.add((method, entry.name))
    mode = "explicit" if entries or explicit else "inferred"
    selected = {e.source for e in entries}
    excluded = {k: v for k, v in source.imports.items() if k not in selected}
    for name, node in source.functions.items():
        excluded.pop(name, None)
        if name in selected:
            continue
        if name.startswith("_"):
            excluded[name] = "private"
        elif name in source.blocked and not (
            source.blocked[name] == "refresh operation"
            and surface in ("run", "ui", "web", "tui")
        ):
            excluded[name] = source.blocked[name]
        elif source.exports is not None and name not in source.exports:
            excluded[name] = "outside __all__"
        elif mode == "explicit":
            excluded[name] = "explicit selection"
        else:
            entries.append(
                Entry(
                    "post" if surface == "serve" else "function",
                    "/" + name if surface == "serve" else name,
                    name,
                    (node.decorator_list or [node])[0].lineno,
                )
            )
    return Plan(
        source.path,
        surface,
        mode,
        entries,
        excluded,
        source.incomplete,
        source.exports,
        source.composed,
        source.reviews,
        notes={
            e.source: list(
                _input_notes(source.functions[e.source], surface, source.path)
            )
            for e in entries
            if e.source in source.functions and not e.origin
        },
    )


def describe_composition(review):
    return (
        f"Python {review['python_signature']} (local={review['local']}) "
        f"Hug {review['hug_signature']} "
        + ", ".join(review["dependencies"])
        + (" — " + review["unresolved"] if review["unresolved"] else "")
    )


def matches_source(fn, node, path):
    from typing import Annotated, get_args, get_origin

    from ._signatures import shape

    if (
        Path(fn.__code__.co_filename).resolve() != path
        or fn.__code__.co_firstlineno != (node.decorator_list or [node])[0].lineno
        or inspect.iscoroutinefunction(fn) != isinstance(node, ast.AsyncFunctionDef)
    ):
        return False
    sig = shape(fn)
    args = node.args
    params = [*args.args, *args.kwonlyargs]
    if [p.arg for p in params] != list(sig.parameters):
        return False
    defaults = (
        [None] * (len(args.args) - len(args.defaults))
        + args.defaults
        + args.kw_defaults
    )
    for param, default in zip(params, defaults):
        live = sig.parameters[param.arg]
        if (default is None) != (live.default is live.empty):
            return False
        if isinstance(default, ast.Constant) and (
            type(live.default) is not type(default.value)
            or live.default != default.value
        ):
            return False
        if param.arg.startswith("_") or param.annotation is None:
            continue
        hint = live.annotation
        if isinstance(hint, str):
            if hint != ast.unparse(param.annotation) and hint != literal(
                param.annotation
            ):
                return False
        elif isinstance(param.annotation, ast.Name) and param.annotation.id in (
            "int",
            "str",
            "bool",
            "float",
            "bytes",
        ):
            if get_origin(hint) is Annotated:
                hint = get_args(hint)[0]
            if getattr(hint, "__name__", None) != param.annotation.id:
                return False
    return True


def reconcile(module, fn, review):
    from ._composition import Plan
    from ._local_calls import raw

    if not review and not getattr(fn, "__hug_inject__", None):
        return
    if not review or review["unresolved"] or not getattr(fn, "__hug_inject__", None):
        raise ValueError(
            f"{fn.__name__}: use literal @hug.inject bindings to local loaders."
        )
    plan = Plan(fn)
    # The source tree is inert. Compare simple declarations before giving
    # the adapter a live operation, including lookups hidden by a prefix.
    path = Path(module.__file__).resolve()
    definitions = {
        node.name: node
        for node in ast.parse(path.read_bytes()).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for step in plan.steps:
        definition = definitions.get(step.function.__name__)
        if definition is None or not matches_source(
            original(step.function), definition, path
        ):
            raise ValueError(
                f"{fn.__name__}: composition changed. Review the loader definitions."
            )
    fields = [
        [name, p.default is p.empty]
        for name, p in plan.fields.items()
        if not name.startswith("_")
    ]
    paths = []
    for step in plan.steps[:-1]:
        loader = step.function
        if (
            vars(module).get(loader.__name__) is not loader
            or loader.__module__ != module.__name__
            or loader.__qualname__ != loader.__name__
            or reserved(module, loader)
        ):
            raise ValueError(f"{fn.__name__}: expected the reviewed local loader.")
        paths.append(
            " <- ".join(
                "private loader" if part.startswith("_") else part
                for part in step.path.split(" <- ")
            )
        )
    wrapped = vars(module).get(fn.__name__)
    if (
        sorted(paths) != sorted(review["dependencies"])
        or fields != review["inputs"]
        or (raw(wrapped) is not wrapped) != review["local"]
    ):
        raise ValueError(
            f"{fn.__name__}: composition changed. Review the loader tree and inputs."
        )


def reserved(module, fn):
    all_entries = declarations(module)
    from ._registry import Group

    for value in vars(module).values():
        if isinstance(value, Group) and (
            fn in value.callbacks or fn in registered(value) or is_provider([value], fn)
        ):
            return True
    return (
        fn in registered(module)
        or hasattr(fn, "__hug_effect__")
        or hasattr(fn, "__hug_provider__")
        or is_provider(all_entries, fn)
        or any(fn in e.callbacks or fn is e.output for e in all_entries)
    )


def check_policy(module, fn, entry):
    for other in declarations(module):
        if other.function is not fn or other is entry:
            continue
        if entry and entry.http and other.http:
            continue
        if entry and entry.kind == other.kind == "cli":
            # Combining HTTP contracts can return copies of a command.
            same_origin = (
                entry.grouped
                and other.grouped
                and entry.line == other.line
                and entry.module_file == other.module_file
            )
            if (
                entry.name == other.name
                or same_origin
                or (
                    not other.callbacks
                    and all(
                        entry.provide.get(key) is provider
                        for key, provider in other.provide.items()
                    )
                )
            ):
                continue
        if (
            entry
            and entry.http
            and other.kind == "cli"
            and other.provide.keys() <= entry.provide.keys()
            and not (other.callbacks or callable(other.output))
        ):
            continue
        if entry and entry.kind == "cli" and other.http:
            missing = set(other.provide).difference(entry.provide)
            if missing:
                raise ValueError(
                    f"{fn.__name__}: binding policy requires CLI provide= for {', '.join(sorted(missing))}."
                )
            # The command planner reconciles HTTP response projections and
            # binds its own providers. Transport-specific authority stays local.
            if (
                entry.command_response is not None or other.kind in ("page", "ui")
            ) and not (
                (other.security and not other.provide)
                or other.inputs
                or other.callbacks
            ):
                continue
        # The policy of a group stays with what that group offers.
        own = not other.grouped and (other.group_checks or other.callbacks)
        if (
            other.provide
            or own
            or other.security
            or other.include is not None
            or callable(other.output)
            or other.inputs
        ):
            raise ValueError(
                f"{fn.__name__}: cannot preserve binding policy. Register separate wrappers around a plain core."
            )


def resolve(module, plan, *, defer_command_policy=False):
    """Never dispatch a guessed raw function in place of a registration."""
    if plan.script:
        return [plan.script.bind(entry) for entry in plan.entries]
    surface = plan.surface
    check_now = surface != "run" or not defer_command_policy
    live = [b for b in bindings(module) if LOCAL.get(b.kind, "serve") == surface]
    if not live and surface in ("ui", "web", "tui"):
        live = [b for b in bindings(module) if b.kind == "page"]
    if plan.composed and surface in ("serve", "run"):
        # An imported group has no local function bodies. Only the mounted
        # subset may fill in these missing declarations. Reconcile any local
        # registrations independently, including when both kinds coexist.
        mounted = [e for e in live if e.grouped and e.module_file != str(plan.path)]
        live = [e for e in live if not any(e is m for m in mounted)]
    else:
        mounted = []
    result = []
    for entry in mounted:
        if check_now:
            check_policy(module, entry.function, entry)
        result.append((entry.function, entry))
    if mounted and plan.mode == "inferred" and not live:
        return result
    if live and plan.mode == "inferred":
        raise ValueError(
            f"Unexpected {surface} registration. Review the dynamic declarations."
        )
    if not live and plan.mode == "inferred":
        exports = vars(module).get("__all__")
        if (
            exports is not None
            and not isinstance(exports, (list, tuple))
            or (list(exports) if exports is not None else None) != plan.exports
        ):
            raise ValueError(
                "Exports changed. Use one literal list or tuple for __all__."
            )
    if live and not plan.narrowed and len(plan.entries) != len(live):
        raise ValueError(
            f"The {surface} registrations changed. Use literal names and mounts."
        )
    for e in plan.entries:
        if e.origin:
            matches = [
                b
                for b in live
                if b.grouped
                and b.kind == e.kind
                and b.name == e.name
                and b.module_file
                and Path(b.module_file).resolve() == Path(e.origin)
                and inspect.isfunction(b.function)
                and b.function.__qualname__ == e.source
                and Path(b.function.__code__.co_filename).resolve() == Path(e.origin)
                and not hasattr(b.function, "__wrapped__")
                and not hasattr(b.function, "__signature__")
                and b.function.__name__ == e.source
                and b.function.__code__.co_firstlineno == e.line
                and b.aliases == e.aliases
                and b.operation_id == e.operation_id
            ]
            if len(matches) != 1:
                raise ValueError(f"{e.name}: mounted registration changed.")
            binding = matches[0]
            check_policy(module, binding.function, binding)
            result.append((binding.function, binding))
            continue
        from ._local_calls import raw

        fn = raw(vars(module).get(e.source))
        definition = original(fn)
        imported = (
            plan.mode == "explicit"
            and any(b.function is fn and b.line == e.line for b in live)
            and getattr(fn, "__module__", None) != module.__name__
        )
        if (
            reserved(module, fn)
            or not imported
            and (
                not inspect.isfunction(fn)
                or fn.__module__ != module.__name__
                or fn.__qualname__ != e.source
                or Path(definition.__code__.co_filename).resolve()
                != plan.path.resolve()
                or definition.__code__.co_firstlineno != e.line
                or hasattr(definition, "__wrapped__")
                or hasattr(fn, "__signature__")
            )
        ):
            raise ValueError(
                f"{e.source}: expected the reviewed local definition, not a provider, callback or replacement."
            )
        if not imported:
            reconcile(module, fn, plan.reviews.get(e.source))
        if plan.mode == "explicit":
            matches = [
                b
                for b in live
                if b.kind == e.kind
                and b.name == e.name
                and b.function is fn
                and b.aliases == e.aliases
                and b.operation_id == e.operation_id
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"{e.name}: registration changed. Check names and mounts."
                )
            entry = matches[0]
        else:
            if (
                protected(fn)
                or any(b.function is fn for b in declarations(module))
                or not runs_alone(module, fn)
            ):
                raise ValueError(
                    f"{e.name} has authored bindings. Select the declared interface."
                )
            entry = (
                Registration("post", e.name, fn, None, {}, None, e.line)
                if surface == "serve"
                else None
            )
        if check_now:
            check_policy(module, fn, entry)
        result.append((fn, entry))
    if not result:
        raise ValueError(
            f"No {surface} entries. Register @hug.{SURFACES[surface]}() or check __all__, mounts and --explicit."
        )
    return result


def main():
    surface, filename, *options = sys.argv[1:]
    try:
        from ._scripts import file_plan

        for key in SURFACES if surface == "inspect" else [surface]:
            plan = file_plan(
                Path(filename),
                key,
                "--explicit" in options,
                forced="--script" in options,
                read_only="--read-only" in options,
            )
            if surface == "docs":
                if not plan.script:
                    raise ValueError(
                        "Choose FILE.py:FUNCTION for function docs, or --script FILE.py for a script with helpers."
                    )
                plan.script.describe()
                return 0
            plan.show()
            if surface != "inspect":
                plan.require_entries()
    except (OSError, SyntaxError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
