"""Apply the file review once to each member of the Rust project inventory."""

import argparse
import ast
import importlib
import json
import os
import re
import sys
from dataclasses import asdict, replace
from pathlib import Path
from types import ModuleType

from . import _native, _worker
from ._registry import _METHODS
from ._surfaces import SURFACES, resolve, scan, select


def public(surface, parts, name, mode):
    if surface == "serve":
        return (
            "/" + "/".join([*parts, name.lstrip("/")]) if mode == "inferred" else name
        )
    if surface == "mcp":
        return re.sub("[^a-zA-Z0-9_]", "_", "_".join([*parts, name]))
    return (" " if surface == "run" else ".").join([*parts, name])


def claim(seen, key, origin):
    if key in seen:
        raise ValueError(f"Collision for {key}: {seen[key]} and {origin}")
    seen[key] = origin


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
        self.modules = {}
        self.plans = {}
        self.names = {}
        self.revisions = {}
        seen = {}
        self.sources = {}
        self.relative = set()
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
                for entry in plan.entries:
                    for label in (entry.name, *entry.aliases):
                        name = public(surface, parts, label, plan.mode)
                        origin = f"{file}:{entry.line} ({entry.source})"
                        for method in _METHODS.get(entry.kind, (surface,)):
                            claim(seen, (surface, method, name), origin)
                        self.names[surface, name] = (file, entry)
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
        for node in tree.body:
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    self.relative.add(file)
                prefix = package[: len(package) + 1 - node.level] if node.level else []
                key = ".".join([*prefix, *([node.module] if node.module else [])])
                for alias in node.names:
                    imports[alias.asname or alias.name] = (key, alias.name)

        def imported(group):
            if group not in imports:
                return None
            key, attr = imports[group]
            origin = self.modules.get(key)
            if (
                not origin
                or not (other := self.source(origin))
                or attr not in other.groups
            ):
                return None
            return [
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
                            origin=str(Path(e.origin).relative_to(self.root))
                            if e.origin
                            else file,
                            public=self.name(file, plan, e),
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
                for key, reason in plan["excluded"].items():
                    print(f"    excluded {key} — {reason}")
        for key, reason in data["excluded"].items():
            print(f"excluded {key} — {reason}")

    def load(self, file):
        path = self.root / file
        if path.resolve() != path or path.read_bytes() != self.revisions[file]:
            raise ValueError(f"{file} changed. Review the project again.")
        root = self.root
        if Path(file).parts[0] == "src":
            root = root / "src"
        if (root / "__init__.py").is_file():
            while (root / "__init__.py").is_file():
                root = root.parent
        elif path.parent == root and file in self.relative:
            root = root.parent
        for base in dict.fromkeys((self.root, self.root / "src", root)):
            if base.is_dir() and not base.is_symlink() and str(base) not in sys.path:
                _worker._use_live_source(base)
                sys.path.insert(0, str(base))
        parts = list(path.relative_to(root).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        module = importlib.import_module(".".join(parts))
        if Path(vars(module).get("__file__") or "").resolve() != path:
            raise ValueError(f"Expected {file}. Check for a shadowing module.")
        return module

    def bind(self, surface):
        target = ModuleType("hug_project")
        selected = []
        seen = {}
        for file, plans in self.plans.items():
            plan = plans[surface]
            if not plan.entries and not (plan.composed and surface == "serve"):
                continue
            module = self.load(file)
            for fn, entry in resolve(module, plan):
                label = entry.name if entry else fn.__name__
                name = public(
                    surface, self.inventory["modules"][file], label, plan.mode
                )
                for method in _METHODS[entry.kind] if entry else (surface,):
                    claim(seen, (method, name), f"{file}:{fn.__name__}")
                if surface == "serve":
                    selected.append(
                        (fn, replace(entry, name=name) if entry.name != name else entry)
                    )
                else:
                    selected.append((name, fn))
            for key in ("__hug_lifespans__", "__hug_module_hooks__", "__hug_assets__"):
                items = vars(target).setdefault(key, [])
                items.extend(x for x in vars(module).get(key, ()) if x not in items)
            for key in ("__hug_docs__", "__hug_pwa__", "__hug_site__"):
                if key in vars(module):
                    if key in vars(target):
                        raise ValueError(
                            f"Multiple project settings for {key}. Choose one owner."
                        )
                    vars(target)[key] = vars(module)[key]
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
        raise ValueError("Unknown command. List commands with hug run .")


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
    # A lone root file retains its adaptive layout, typed review and page launch.
    single = (
        len(project.plans) == 1
        and not options.explicit
        and project.root == Path.cwd()
        and not project.inventory["modules"][next(iter(project.plans))][:-1]
        and "/" not in next(iter(project.plans))
        and "__init__.py" not in project.plans
    )
    sys.argv = (
        [sys.argv[0], next(iter(project.plans))]
        if single
        else [sys.argv[0], "--project-browser", "."]
    )
    if surface == "web":
        sys.argv.append("--web")
        if options.no_open:
            sys.argv.append("--no-open")
    return runtime.main(terminal=terminal, project=None if single else project)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ImportError, SyntaxError, ValueError, OverflowError) as exc:
        print(f"hug: {exc}", file=sys.stderr)
        sys.exit(2)
