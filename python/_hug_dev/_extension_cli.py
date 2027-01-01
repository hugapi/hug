"""Isolated CLI bridge for installed extensions."""

import json
import keyword
import re
import sys
from dataclasses import asdict
from pathlib import Path

from .extensions import (
    Kind,
    _catalog,
    _normalize,
    _reserved_aliases,
    _settings,
    aliases,
    application_sources,
    check_target,
    discover,
    documentation,
    inspect_source,
    interface_review,
    inventory,
    namespace,
    project_plan,
)


def scaffold(name):
    if (
        not re.fullmatch("[a-z][a-z0-9_]*", name)
        or name.endswith("_")
        or keyword.iskeyword(name)
    ):
        raise ValueError(
            "Choose a lowercase Python package name ending in a letter or digit"
        )
    if name == "hug" or name in sys.stdlib_module_names or name in _reserved_aliases():
        raise ValueError(
            f"Reserved name {name}. Choose a different package and decorator name"
        )
    hooks, _, conflicts, installed = _catalog(set())
    key = ("alias", name)
    if (
        key in hooks
        or key in conflicts
        or _normalize(name) in installed
        or any(name in packages for packages in installed.values())
    ):
        raise ValueError(
            f"An installed extension already claims {name}. Choose another name"
        )
    root = Path(name)
    root.mkdir()
    package = root / name
    package.mkdir()
    dist = _normalize(name)
    (root / "pyproject.toml").write_text(f'''[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"
[project]
name = "{dist}"
version = "0.1.0"
dependencies = ["hug-dev>=3.0.0a3,<4"]
[project.entry-points."hug.extensions"]
"{dist}" = "{name}"
[tool.setuptools.package-data]
{name} = ["hug-extension.json", "py.typed"]
''')
    (package / "hug-extension.json").write_text(
        json.dumps(
            {
                "api": [1, 1],
                "hooks": [
                    {"kind": "decorator", "name": name, "target": name + ":decorate"}
                ],
            },
            indent=2,
        )
    )
    (package / "py.typed").touch()
    (package / "__init__.py").write_text("""def decorate():
    # This placeholder preserves direct calls. Add metadata here only when needed.
    def mark(function):
        return function

    return mark
""")


def _completion(shell):
    from . import _native

    enabled, _ = _settings()
    hooks, issues = inventory()
    for issue in issues:
        print(issue, file=sys.stderr)
    commands = {}
    for hook in hooks:
        if (
            namespace(hook.kind) != "command"
            or _normalize(hook.distribution) not in enabled
        ):
            continue
        spec = (
            asdict(hook.completion)
            if hook.completion
            else {"flags": {}, "positional": []}
        )
        spec["flags"].update({"--preview": None, "--dry-run": None})
        commands[hook.name] = spec
    for verb, kind in (("inspect", None), ("docs", Kind.DOCS)):
        names = sorted(
            {h.distribution for h in hooks if kind is None or h.kind == kind}
        )
        commands[f"extensions {verb}"] = {"flags": {}, "positional": [names]}
    manifest = json.dumps(commands, sort_keys=True, separators=(",", ":"))
    script = _native.completion_script(shell, "hug", manifest, extensions=True)
    if not script or len(manifest) >= 1_048_576:
        raise ValueError(
            "Choose bash, zsh, fish or powershell with a valid completion catalog under 1 MiB"
        )
    print(script)


def _protocol_review(hook, args, hooks):
    """Use only literal completion metadata to skip actions and flag values."""
    command = next(
        (
            h
            for h in hooks
            if h.distribution == hook.distribution
            and h.name == hook.name
            and namespace(h.kind) == "command"
        ),
        hook,
    )
    hints = command.completion
    flags = hints.flags if hints else {}
    actions = hints.positional[0] if hints and hints.positional else ()
    words = iter(args)
    paths = []
    for word in words:
        if word.startswith("-"):
            if flags.get(word) is not None:
                next(words, None)
        elif word not in actions or Path(word).exists():
            paths.append(word)
    target = paths[-1] if paths else "."
    entries = []
    seen = {}
    for path, parts, _ in application_sources(target):
        declarations = list(inspect_source(path, hook.distribution))
        if args and args[0] == "check":
            for declaration in declarations:
                for marker in declaration["decorators"]:
                    if "public" not in marker:
                        continue
                    key = (
                        marker["member"],
                        tuple(marker["references"]),
                        marker["public"],
                    )
                    here = f"{path}:{marker['line']}"
                    if key in seen:
                        raise ValueError(
                            f"Duplicate {key[0]} {key[2]} at {seen[key]} and {here}"
                        )
                    seen[key] = here
        candidates = (
            {} if declarations or "--explicit" in args else interface_review(path)
        )
        entries.append(
            {
                "path": str(path),
                "prefix": parts,
                "declarations": declarations,
                "candidates": candidates,
            }
        )
    print(json.dumps({"executed": False, "modules": entries}, indent=2))


def main(action, *args):
    if action == "extensions":
        verb, *rest = args or ("list",)
        if verb == "completion" and len(rest) == 1:
            return _completion(rest[0])
        if verb == "stubs" and not rest:
            for name, target in sorted(aliases().items()):
                module, attr = target.split(":")
                print(f"from {module} import {attr} as {name}")
            return
        if verb == "docs" and len(rest) == 1:
            print(json.dumps(documentation(rest[0]), indent=2))
            return
        if verb == "inspect" and len(rest) == 3 and rest[1] == "--source":
            if not any(
                _normalize(h.distribution) == _normalize(rest[0])
                for h in inventory()[0]
            ):
                raise ValueError(f"Missing or disabled {rest[0]}")
            print(json.dumps(list(inspect_source(Path(rest[2]), rest[0])), indent=2))
            return
        if verb == "new" and len(rest) == 1:
            return scaffold(rest[0])
        if (verb == "inspect" and len(rest) != 1) or (
            verb != "inspect" and (rest or verb not in ("list", "check"))
        ):
            raise ValueError(
                "Use hug extensions [list | check | stubs | completion SHELL | inspect DIST [--source FILE] | docs DIST | new PACKAGE]"
            )
        if verb == "check":
            hooks = discover()
            for hook in hooks:
                if not check_target(hook):
                    print(
                        f"Unverified binding {hook.target} (check at runtime)",
                        file=sys.stderr,
                    )
            for dist in {h.distribution for h in hooks if h.kind == Kind.DOCS}:
                documentation(dist)
            for dist in {h.distribution for h in hooks if h.kind == Kind.MCP}:
                from ._mcp import ExtensionTools

                tools = ExtensionTools(dist, (), False)
                if any(plan.incomplete for _, plan in tools.tools):
                    print(
                        f"{dist}: incomplete MCP review, verify at runtime",
                        file=sys.stderr,
                    )
            for h in hooks:
                if (
                    h.kind == Kind.PANEL
                    and sum(
                        d.distribution == h.distribution
                        and d.kind == Kind.DOCS
                        and d.target == h.target
                        for d in hooks
                    )
                    != 1
                ):
                    raise ValueError(
                        f"Expected one matching docs hook for panel {h.name}"
                    )
                if h.kind == Kind.INSPECT and not any(
                    d.distribution == h.distribution
                    and d.kind == Kind.DECORATOR
                    and d.target == h.target
                    for d in hooks
                ):
                    raise ValueError(f"Expected a matching decorator for {h.name}")
            return
        hooks, issues = inventory()
        for issue in issues:
            print(issue, file=sys.stderr)
        if rest:
            hooks = [
                h for h in hooks if _normalize(h.distribution) == _normalize(rest[0])
            ]
            if not hooks:
                raise ValueError(
                    f"Missing or disabled {rest[0]}. Check pip install {rest[0]}"
                )
        print(json.dumps([asdict(h) for h in hooks], indent=2))
        return
    hooks, issues = inventory()
    interface = action == "--interface"
    if interface:
        action, mode, *args = args
    for hook in hooks:
        if (
            namespace(hook.kind) == ("protocol" if interface else "command")
            and action == hook.name
        ):
            protocol = any(
                h.kind == Kind.PROTOCOL
                and h.distribution == hook.distribution
                and h.name == action
                for h in hooks
            )
            if protocol and (
                "--preview" in args
                or "--dry-run" in args
                or args
                and args[0] in ("inspect", "check", "docs")
            ):
                if args and args[0] == "docs":
                    print(documentation(hook.distribution)[action])
                    return
                return _protocol_review(hook, args, hooks)
            if "--preview" in args or "--dry-run" in args:
                selectors = [a for a in args if a.startswith("@")]
                if len(selectors) > 1:
                    raise ValueError("Preview one project call at a time")
                selector = selectors[0] if selectors else ""
                calls = (
                    project_plan(action, selector[1:])
                    if selector.startswith("@")
                    else ()
                )
                filename = (
                    "app.py"
                    if calls
                    else next(
                        (
                            a.split(":", 1)[0]
                            for a in args
                            if a.split(":", 1)[0].endswith(".py")
                        ),
                        "app.py",
                    )
                )
                path = Path(filename)
                entries = (
                    list(inspect_source(path, hook.distribution))
                    if path.is_file()
                    else []
                )
                print(
                    json.dumps(
                        {
                            "command": asdict(hook),
                            "executed": False,
                            "plan": [c.preview() for c in calls],
                            "declarations": entries,
                        },
                        indent=2,
                    )
                )
                return
            if _normalize(hook.distribution) not in _settings()[0]:
                raise ValueError(
                    f"Enable {hook.distribution} in [tool.hug.extensions].enabled"
                )
            return (
                hook.load()(list(args), mode=mode)
                if interface
                else hook.load()(list(args))
            )
    if issues:
        raise ValueError(f'Unknown command "{action}". ' + "\n".join(issues))
    raise ValueError(f'Unknown command "{action}". Try hug --help.')


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, OSError, LookupError, SyntaxError) as error:
        sys.exit(f"hug: {error}")
