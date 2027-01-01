"""Apply the file review once to each member of the Rust project inventory."""

import argparse
import ast
import importlib
import json
import os
import sys
from dataclasses import asdict, replace
from pathlib import Path
from types import ModuleType

from . import _native, _worker
from ._composition import _InjectionError
from ._native import project_name as public
from ._registry import _METHODS, bindings
from ._surfaces import SURFACES, describe_composition, resolve, scan, select


def claim(seen, key, origin):
    if key in seen:
        raise ValueError(f"Collision for {key}: {seen[key]} and {origin}")
    seen[key] = origin


def module_statements(tree):
    """Follow module-level control flow without entering functions or classes."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.stmt):
            yield node
        if isinstance(
            node, (ast.stmt, ast.ExceptHandler, ast.match_case)
        ) and not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            yield from module_statements(node)


def alias_module(source, destination, count, path):
    """Publish the same package chain under both local import spellings."""
    # Import normally links a child on its parent. A sys.modules cache hit
    # skips that step, so preserve it for each package as well as the leaf.
    # Check the leaf even if a conflicting parent prevents alias publication.
    prior = sys.modules.get(destination)
    if (
        prior
        and prior is not sys.modules[source]
        and Path(vars(prior).get("__file__") or "").resolve() == path
    ):
        raise ValueError(
            f"{path.name} was imported twice. Use consistent package-relative imports."
        )
    names = source.split(".")
    aliases = destination.split(".")
    parent = None
    if len(aliases) > count:
        parent = importlib.import_module(".".join(aliases[:-count]))
    for remaining in reversed(range(count)):
        original = ".".join(names[: len(names) - remaining])
        alias = ".".join(aliases[: len(aliases) - remaining])
        module = sys.modules[original]
        existing = sys.modules.setdefault(alias, module)
        if existing is not module:
            # A prior relative import and an absolute import may already
            # have created distinct namespace objects for the same directory.
            # Link only the shared descendant, leaving both parents intact.
            if (
                remaining
                and existing
                and set(vars(existing).get("__path__", ())).intersection(
                    vars(module).get("__path__", ())
                )
            ):
                parent = existing
                continue
            # A previously imported package owns this name. Never graft
            # project children onto it or replace its attributes.
            return
        if parent is not None:
            vars(parent).setdefault(aliases[-remaining - 1], module)
        parent = module


class Project:
    def __init__(self, options, surfaces):
        if options.root.is_symlink():
            raise ValueError("Choose a directory without a symbolic link.")
        self.root = options.root.resolve(strict=True)
        self.options = options
        self.surfaces = surfaces
        self.inventory = json.loads(
            _native.project_sources(self.root, options.exclude, options.depth)
        )
        if len(surfaces) == 1 and surfaces[0] in ("ui", "web", "tui"):
            self.boundaries = self.boundary_state()
        self.modules = {}
        self.plans = {}
        self.names = {}
        self.revisions = {}
        seen = {}
        self.sources = {}
        self.relative = set()
        self.package_roots = set()
        self.settings = set()
        self.unresolved = []
        templates = {}
        routes = {}
        for file, parts in self.inventory["modules"].items():
            claim(self.modules, ".".join(parts), file)
        for file, parts in self.inventory["modules"].items():
            try:
                source = self.source(file)
                plans = {s: select(source, s, options.explicit) for s in surfaces}
            except ValueError as exc:
                raise ValueError(f"{file}: {exc}") from None
            self.plans[file] = plans
            for surface, plan in plans.items():
                if (
                    surface in ("ui", "web", "tui")
                    and plan.mode == "inferred"
                    and any(e.source.startswith("_") for e in source.entries)
                ):
                    for e in plan.entries:
                        plan.excluded[e.source] = (
                            "review private registrations before opening this module"
                        )
                    plan.entries.clear()
                if plan.composed and surface in ("serve", "run"):
                    plan.entries.clear()
                    plan.excluded["mount"] = (
                        "unresolved mount, include the defining module"
                    )
                    self.unresolved.append(file)
                for entry in plan.entries:
                    for label in (entry.name, *entry.aliases):
                        name = public(surface, parts, label, plan.mode)
                        source_file = (
                            Path(entry.origin).relative_to(self.root)
                            if entry.origin
                            else file
                        )
                        origin = (
                            f"{source_file}:{entry.line} ({entry.source}, via {file})"
                        )
                        if surface == "serve" and entry.operation_id:
                            claim(seen, ("operation_id", entry.operation_id), origin)
                        for method in _METHODS.get(entry.kind, (surface,)):
                            claim(seen, (surface, method, name), origin)
                            if surface == "serve":
                                candidates = routes if "{" in name else templates
                                for previous, kind, first in candidates.get(method, ()):
                                    if _native.route_conflict(
                                        name, entry.kind, previous, kind
                                    ):
                                        raise ValueError(
                                            f"Collision for {method} {previous} and {name}: {first} and {origin}"
                                        )
                                routes.setdefault(method, []).append(
                                    (name, entry.kind, origin)
                                )
                                if "{" in name:
                                    templates.setdefault(method, []).append(
                                        (name, entry.kind, origin)
                                    )
                        self.names[surface, name] = (file, entry)
        for (surface, name), (file, entry) in self.names.items():
            if surface == "run":
                words = name.split()
                for end in range(1, len(words)):
                    parent = self.names.get(("run", " ".join(words[:end])))
                    if parent:
                        raise ValueError(
                            f"A command hides a nested command {name}: {parent[0]}:{parent[1].line} and {file}:{entry.line}"
                        )
        if options.tool:
            for name in options.tool:
                if ("mcp", name) not in self.names:
                    raise ValueError(
                        f"Unknown project tool {name!r}. Check hug mcp . --preview."
                    )
            for file, plans in self.plans.items():
                plan = plans["mcp"]
                plan.entries = [
                    e for e in plan.entries if self.name(file, plan, e) in options.tool
                ]
                plan.narrowed = True

    def boundary_state(self):
        # A trust ticket covers the same tree and rules. No second catalog scan.
        return (
            [
                (stamp.st_dev, stamp.st_ino, stamp.st_mtime_ns, stamp.st_ctime_ns)
                for d in self.inventory["directories"]
                for stamp in [Path(d).stat(follow_symlinks=False)]
            ],
            [Path(p).read_bytes() for p in self.inventory["inputs"]],
        )

    def current(self):
        return self.boundaries == self.boundary_state() and all(
            (self.root / file).resolve() == self.root / file
            and (self.root / file).read_bytes() == revision
            for file, revision in self.revisions.items()
        )

    def source(self, file):
        if file in self.sources:
            return self.sources[file]
        self.sources[file] = None
        path = self.root / file
        self.revisions[file] = path.read_bytes()
        tree = ast.parse(self.revisions[file], filename=file)
        parts = self.inventory["modules"][file]
        package = parts if path.name == "__init__.py" else parts[:-1]
        imports = {}
        statements = list(module_statements(tree))
        for node in statements:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    imports[alias.asname or top] = (
                        "",
                        alias.name if alias.asname else top,
                    )
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    self.relative.add(file)
                    if path.parent in (self.root, self.root / "src"):
                        self.package_roots.add(path.parent)
                prefix = package[: len(package) + 1 - node.level] if node.level else []
                key = ".".join([*prefix, *([node.module] if node.module else [])])
                for alias in node.names:
                    imports[alias.asname or alias.name] = (key, alias.name)

        def qualified(expr):
            head, *tail = expr.split(".")
            if head not in imports:
                return expr
            return ".".join(filter(None, (*imports[head], *tail)))

        for node in statements:
            expressions = list(getattr(node, "decorator_list", ()))
            if isinstance(node, (ast.Expr, ast.Assign, ast.AnnAssign)):
                expressions.append(node.value)
            for expr in expressions:
                if expr is not None and qualified(
                    ast.unparse(expr.func if isinstance(expr, ast.Call) else expr)
                ) in {"hug.lifespan", "hug.site", "hug.assets", "hug.pwa"}:
                    self.settings.add(file)

        def imported(group):
            key, _, attr = qualified(group).rpartition(".")
            origin = self.modules.get(key)
            if (
                not origin
                or not (other := self.source(origin))
                or other.composed
                or attr not in other.groups
            ):
                return None
            return other.names.get(attr, ""), [
                replace(e, origin=e.origin or str(other.path))
                for e in other.groups[attr]
            ]

        self.sources[file] = scan(path, tree=tree, imported=imported)
        return self.sources[file]

    def name(self, file, plan, entry):
        return public(
            plan.surface, self.inventory["modules"][file], entry.name, plan.mode
        )

    def report(self):
        modules = []
        for file, plans in self.plans.items():
            parts = self.inventory["modules"][file]
            interfaces = {}
            for surface, plan in plans.items():
                interfaces[surface] = {
                    "mode": plan.mode,
                    "incomplete": plan.incomplete,
                    "rule": "--explicit"
                    if self.options.explicit
                    else "registration"
                    if plan.mode == "explicit"
                    else "__all__"
                    if plan.exports is not None
                    else "public local definition",
                    "entries": [
                        dict(
                            asdict(e),
                            notes=(plan.notes or {}).get(e.source, []),
                            **(
                                {"composition": plan.reviews[e.source]}
                                if e.source in plan.reviews
                                else {}
                            ),
                            origin=str(Path(e.origin).relative_to(self.root))
                            if e.origin
                            else file,
                            public=self.name(file, plan, e),
                            public_aliases=[
                                public(surface, parts, alias, plan.mode)
                                for alias in e.aliases
                            ],
                        )
                        for e in plan.entries
                    ],
                    "excluded": plan.excluded,
                }
            modules.append({"file": file, "namespace": parts, "interfaces": interfaces})
        return {"modules": modules, "excluded": self.inventory["excluded"]}

    def show(self):
        data = self.report()
        if self.options.json:
            print(json.dumps(data, indent=2))
            return
        for module in data["modules"]:
            print(" / ".join(module["namespace"]) or ".", module["file"])
            for surface, plan in module["interfaces"].items():
                print(
                    " ",
                    surface,
                    plan["mode"],
                    plan["rule"],
                    "(incomplete)" if plan["incomplete"] else "",
                )
                for e in plan["entries"]:
                    print(
                        f"    {e['kind']} {e['public']} <- {e['origin']}:{e['line']} {e['source']}"
                    )
                    for note in e["notes"]:
                        print("      " + note)
                    if "composition" in e:
                        print("      " + describe_composition(e["composition"]))
                    for alias in e["public_aliases"]:
                        print(f"      alias {alias}")
                for key, reason in plan["excluded"].items():
                    print(f"    excluded {key} — {reason}")
        for key, reason in data["excluded"].items():
            print(f"excluded {key} — {reason}")

    def load(self, file):
        path = self.root / file
        if path.resolve() != path or path.read_bytes() != self.revisions[file]:
            raise ValueError(f"{file} changed. Review the project again.")
        if b"# /// script" in self.revisions[file]:
            from ._requirements import verify

            if script := json.loads(_native.project_script(path)):
                verify(script["requires_python"], script["dependencies"])
        root = self.root
        if Path(file).parts[0] == "src":
            root = root / "src"
        if (root / "__init__.py").is_file():
            while (root / "__init__.py").is_file():
                root = root.parent
        elif root in self.package_roots:
            # Every sibling shares the namespace, including modules imported
            # by another module before their own lifespan is registered.
            root = root.parent
        for base in dict.fromkeys((self.root, self.root / "src", root)):
            if base.is_dir() and not base.is_symlink() and str(base) not in sys.path:
                _worker._use_live_source(base)
                sys.path.insert(0, str(base))
        parts = list(path.relative_to(root).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        key = ".".join(parts)
        # The plan already removed src and package initializers. Keep the
        # entire remaining path so sibling packages never share a leaf alias.
        namespace = self.inventory["modules"][file]
        short = ".".join(namespace)
        if (
            short
            and short != key
            and (prior := sys.modules.get(short))
            and Path(vars(prior).get("__file__") or "").resolve() == path
        ):
            alias_module(short, key, len(namespace), path)
        try:
            module = importlib.import_module(key)
        except ModuleNotFoundError as exc:
            if exc.name == key:
                raise ValueError(
                    f"Cannot load {file} as {key}. Check for a shadowing package."
                ) from None
            raise
        if Path(vars(module).get("__file__") or "").resolve() != path:
            raise ValueError(f"Expected {file}. Check for a shadowing module.")
        if short and short != key:
            alias_module(key, short, len(namespace), path)
        return module

    def bind(self, surface):
        target = ModuleType("hug_project")
        selected = []
        owners = {}
        documented = []
        seen = {}
        active = any(plans[surface].entries for plans in self.plans.values())
        for file in sorted(self.plans, key=lambda f: f not in self.relative):
            plan = self.plans[file][surface]
            if not plan.entries and not (
                active and surface == "serve" and file in self.settings
            ):
                continue
            try:
                module = self.load(file)
                resolved = resolve(module, plan) if plan.entries else ()
            except (Exception, SystemExit) as exc:
                if surface != "mcp" or type(exc) is _InjectionError:
                    raise
                from ._mcp import _RegistrationError

                names = ", ".join(e.source for e in plan.entries)
                raise _RegistrationError(
                    f"{file} ({names}): cannot import or bind tools ({type(exc).__name__}). "
                    "Check the project dependencies and reviewed definitions."
                ) from None
            if not plan.entries and any(b.http for b in bindings(module)):
                raise ValueError(
                    f"{file}: unexpected HTTP registration. Use literal top-level declarations."
                )
            docs = vars(module).get("__hug_docs__") or {}
            for fn, entry in resolved:
                label = entry.name if entry else fn.__name__
                name = public(
                    surface, self.inventory["modules"][file], label, plan.mode
                )
                for method in _METHODS[entry.kind] if entry else (surface,):
                    claim(seen, (method, name), f"{file}:{fn.__name__}")
                if surface == "serve":
                    binding = replace(entry, name=name) if entry.name != name else entry
                    selected.append((fn, binding))
                    if not entry.grouped or any(
                        entry is b for b in docs.get("bindings", ())
                    ):
                        documented.append(binding)
                else:
                    selected.append((name, fn))
            for key in ("__hug_lifespans__", "__hug_module_hooks__", "__hug_assets__"):
                items = vars(target).setdefault(key, [])
                items.extend(x for x in vars(module).get(key, ()) if x not in items)
            for key in ("__hug_docs__", "__hug_pwa__", "__hug_site__"):
                if key in vars(module):
                    setting = vars(module)[key]
                    if key == "__hug_docs__":
                        setting = {k: v for k, v in setting.items() if k != "bindings"}
                        if vars(target).get(key) == setting:
                            continue
                    if key in owners:
                        raise ValueError(
                            f"Conflicting {key} in {owners[key]} and {file}. Choose one owner."
                        )
                    owners[key] = file
                    vars(target)[key] = setting
                    if key == "__hug_site__":
                        target.__file__ = module.__file__
        if surface == "serve":
            target.__hug_bindings__ = [entry for _, entry in selected]
            target.__hug_docs__ = {
                **vars(target).get("__hug_docs__", {"openapi_url": "/openapi.json"}),
                "bindings": documented,
            }
        if not selected:
            raise ValueError(
                f"No {surface} entries. Check --explicit, exports and exclusions."
            )
        return target, selected

    def run(self, words):
        if not words:
            self.show()
            return 0
        for size in range(len(words), 0, -1):
            name = " ".join(words[:size])
            if ("run", name) in self.names:
                file, _entry = self.names["run", name]
                plan = self.plans[file]["run"]
                local = " ".join(words[len(self.inventory["modules"][file]) : size])
                return _worker._application(
                    str(plan.path),
                    local,
                    "command",
                    words[size:],
                    None,
                    None,
                    project=(self.load(file), plan),
                )
        matches = [
            name
            for surface, name in self.names
            if surface == "run" and name.endswith(" " + words[0])
        ]
        root = self.options.root
        hint = f" or try hug run {root} {matches[0]} ..." if len(matches) == 1 else ""
        raise ValueError(f"Unknown command. List commands with hug run {root}{hint}")


def main():
    tag, action, *words = sys.argv[1:]
    _worker._handshake(tag)
    parser = argparse.ArgumentParser(prog=f"hug {action}", allow_abbrev=False)
    parser.add_argument("root", type=Path)
    parser.add_argument("--explicit", action="store_true")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--depth", type=int)
    parser.add_argument("--no-recursive", dest="depth", action="store_const", const=0)
    parser.set_defaults(tool=[], json=False, no_open=False)
    if action == "mcp":
        parser.add_argument("--tool", action="append")
    if action in ("inspect", "list"):
        parser.add_argument("--discovery", action="store_true")
        parser.add_argument("--json", action="store_true")
    if action == "serve":
        parser.add_argument("--watch", action="store_true")
    if action == "web":
        parser.add_argument("--no-open", action="store_true")
    rest = []
    if action == "run":
        found = False
        value = False
        for i, word in enumerate(words):
            if value:
                value = False
            elif word in ("--depth", "--exclude"):
                value = True
            elif not word.startswith("-"):
                if found:
                    rest, words = words[i:], words[:i]
                    break
                found = True
    options = parser.parse_args(words)
    surface = {"dev": "serve", "completion": "run"}.get(action, action)
    project = Project(options, [surface] if surface in SURFACES else list(SURFACES))
    if action == "completion":
        print(json.dumps([name.split() for _, name in project.names]))
        return 0
    if options.preview or surface not in SURFACES:
        project.show()
        if surface not in SURFACES:
            return 0
    if project.unresolved:
        raise ValueError(
            f"{', '.join(project.unresolved)}: unresolved mount. Include its source or use a literal group import."
        )
    if options.preview and surface == "run" and not project.names:
        raise ValueError("No run entries. Check --explicit, exports and exclusions.")
    if surface == "mcp" and not project.names:
        raise ValueError("No MCP tools. Check __all__, @hug.mcp() and --explicit.")
    if surface == "serve" and not project.names:
        raise ValueError("No serve entries. Check --explicit, exports and exclusions.")
    if surface in ("ui", "web", "tui"):
        if not project.names and project.plans:
            raise ValueError(
                f"No {surface} entries. Check private registrations, exports and --explicit."
            )
        # A lone root file retains its adaptive layout, typed review and page launch.
        single = (
            len(project.plans) == 1
            and not options.explicit
            and project.root == Path.cwd()
            and "/" not in next(iter(project.plans))
            and "__init__.py" not in project.plans
        )
        if not single and (project.root / "hug.layout.toml").exists():
            raise ValueError(
                "Use --project-browser . to review a saved multi-module layout."
            )
    if options.preview:
        return 0
    if surface == "run":
        return project.run(rest)
    if surface == "serve":
        if "HUG_INTERNAL_PORT" in os.environ:
            _native.prepare_dev(int(os.environ["HUG_INTERNAL_PORT"]))
        return _worker._application(
            str(project.root), "", "dev", [], None, None, project=project
        )
    if surface == "mcp":
        from ._mcp import _serve

        _serve(project.root, None, project=project)
        return 0
    from . import _app_session as runtime

    terminal = None
    if surface == "tui":
        from .tui import run as terminal

        if not sys.stdin.isatty() or not sys.stdout.isatty():
            parser.error("Open an interactive terminal before starting a trusted app.")
    else:
        import hug_flutter

        _worker._handshake(hug_flutter.PROTOCOL_TAG)
        runtime.ROOT = Path(hug_flutter.__file__).parent
    sys.argv = (
        [sys.argv[0], next(iter(project.plans))]
        if single
        else [sys.argv[0], "--project-browser", "."]
    )
    if surface == "web":
        sys.argv.append("--web")
        if options.no_open:
            sys.argv.append("--no-open")
    return runtime.main(terminal=terminal, project=project)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ImportError, SyntaxError, ValueError, OverflowError) as exc:
        print(f"hug: {exc}", file=sys.stderr)
        sys.exit(2)
