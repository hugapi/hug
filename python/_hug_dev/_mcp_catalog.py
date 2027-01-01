"""Read explicit, module-level MCP registrations without importing application code."""

import ast
from dataclasses import dataclass

from ._surfaces import matches_source


@dataclass
class Catalog:
    path: object
    variable: str
    registrations: dict
    names: tuple
    hidden: set

    def show(self):
        for (kind, key, version), node in self.registrations.items():
            if not self.names or (kind == "tool" and key in self.names):
                suffix = f"@{version}" if version is not None else ""
                origin = node.name if node is not None else f"{self.variable}.as_tools"
                if (kind, key, version) in self.hidden:
                    suffix += " [hidden]"
                print(f"  {kind} {key}{suffix} <- {origin}")

    def bind(self, module):
        from ._mcp_app import MCP, _order

        app = vars(module).get(self.variable)
        if type(app) is not MCP:
            raise ValueError("Expected a single MCP application")
        if app._filters:
            raise ValueError("Run the file directly to apply enable or disable")
        if app._hidden != self.hidden:
            raise ValueError("MCP declaration visibility changed during import")
        active = {
            (kind, key): fn
            for kind, catalog in (
                ("tool", app._tools),
                ("resource", app._resources),
                ("prompt", app._prompts),
            )
            for key, fn in catalog.items()
        }
        actual = {}
        if app._completion is not None:
            actual["completion", "complete", None] = app._completion
        if app._versions.keys() - active.keys():
            raise ValueError("MCP registrations changed during import")
        for (kind, key), fn in active.items():
            versions = app._versions.get((kind, key))
            if versions is None:
                actual[kind, key, None] = fn
                continue
            if not versions or versions[max(versions, key=_order)].fn is not fn:
                raise ValueError("MCP active version changed during import")
            for version, definition in versions.items():
                actual[kind, key, version] = definition.fn
        if actual.keys() != self.registrations.keys():
            raise ValueError("MCP registrations changed during import")
        from copy import copy

        result = copy(app)
        if self.names:
            result._tools = {k: fn for k, fn in app._tools.items() if k in self.names}
            result._resources = {}
            result._prompts = {}
            result._completion = None
            result._versions = {
                k: versions
                for k, versions in app._versions.items()
                if k[0] == "tool" and k[1] in self.names
            }
        # Repeated definitions leave only the final function bound in the module.
        # Still verify the source identity of every registered implementation.
        bindings = {
            node.name: node for node in self.registrations.values() if node is not None
        }
        for registration, fn in actual.items():
            node = self.registrations[registration]
            if node is None:
                if fn not in app._adapters or fn.__name__ != registration[1]:
                    raise ValueError("MCP adapter changed during import")
                continue
            if (
                bindings[node.name] is node and vars(module).get(node.name) is not fn
            ) or not matches_source(fn, node, self.path):
                raise ValueError("MCP function changed during import")
        return result


def review_app(path, names):
    tree = ast.parse(path.read_bytes(), filename=str(path))
    constructors = set()
    decorators = set()
    apps = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            constructors.update(
                (a.asname or "hug") + ".MCP" for a in node.names if a.name == "hug"
            )
            decorators.update(
                (a.asname or "hug") + ".mcp" for a in node.names if a.name == "hug"
            )
        elif (
            isinstance(node, ast.ImportFrom) and node.module == "hug" and not node.level
        ):
            constructors.update(
                a.asname or "MCP" for a in node.names if a.name == "MCP"
            )
            decorators.update(a.asname or "mcp" for a in node.names if a.name == "mcp")
        elif (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and isinstance(node.value, ast.Call)
            and ast.unparse(node.value.func) in constructors
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                raise ValueError("Assign MCP to a single module variable")
            apps.append(targets[0].id)
    if not apps:
        return None
    if len(apps) != 1:
        raise ValueError(
            "Use one MCP application per file or run the chosen app directly"
        )
    hidden = set()
    registrations = {}
    versioned = {}
    composed = {f"{apps[0]}.{action}" for action in ("enable", "disable", "mount")}
    for node in tree.body:
        if not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ) and any(
            isinstance(part, ast.Attribute) and ast.unparse(part) in composed
            for part in ast.walk(node)
        ):
            raise ValueError(
                "This catalog is assembled at runtime. Run the file directly."
            )
        if (
            isinstance(node, ast.Expr)
            and isinstance(call := node.value, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "as_tools"
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == apps[0]
        ):
            from ._mcp_surfaces import names as adapter_names

            if call.keywords or not all(
                isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                for arg in call.args
            ):
                raise ValueError(
                    "Select literal resource or prompt groups for discovery"
                )
            for key in adapter_names([arg.value for arg in call.args]):
                if ("tool", key) in versioned:
                    raise ValueError("Duplicate MCP adapter name")
                if key in (names or ()):
                    raise ValueError("Run the whole app to include its adapted catalog")
                versioned["tool", key] = False
                registrations["tool", key, None] = None
            continue
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            call = decorator if isinstance(decorator, ast.Call) else None
            attr = call.func if call else decorator
            if (
                not isinstance(attr, ast.Attribute)
                or not isinstance(attr.value, ast.Name)
                or attr.value.id != apps[0]
            ):
                continue
            kind = attr.attr
            if kind == "completion":
                token = ("completion", "complete", None)
                if token in registrations or (call and (call.args or call.keywords)):
                    raise ValueError("Register one completion handler per application")
                registrations[token] = node
                continue
            if kind not in ("tool", "resource", "prompt"):
                continue
            args = list(call.args) if call else []
            version = None
            hide = False
            if call:
                for keyword in call.keywords:
                    if keyword.arg == "hidden":
                        if (
                            not isinstance(keyword.value, ast.Constant)
                            or type(keyword.value.value) is not bool
                        ):
                            raise ValueError("Use a literal boolean for hidden")
                        hide = keyword.value.value
                        continue
                    if keyword.arg == "version":
                        if not isinstance(keyword.value, ast.Constant) or type(
                            keyword.value.value
                        ) not in (str, int):
                            raise ValueError("Use a literal MCP version for discovery")
                        version = str(keyword.value.value)
                        if not version or not version.isprintable() or "@" in version:
                            raise ValueError("Use a printable MCP version without @")
                        continue
                    if keyword.arg in ("timeout", "run_in_thread") and kind == "tool":
                        continue
                    if keyword.arg == "name" and kind == "resource":
                        continue
                    if keyword.arg in (
                        "output_schema",
                        "title",
                        "description",
                        "tags",
                        "annotations",
                        "mime_type",
                        "meta",
                        "icons",
                    ):
                        continue
                    if keyword.arg != ("uri" if kind == "resource" else "name"):
                        raise ValueError(
                            "Use literal MCP names or run the application directly"
                        )
                    args.append(keyword.value)
            if not args and kind != "resource":
                key = node.name
            elif (
                len(args) == 1
                and isinstance(args[0], ast.Constant)
                and isinstance(args[0].value, str)
            ):
                key = args[0].value
            else:
                raise ValueError("Use a literal name or URI for MCP discovery")
            if (
                not key
                or not key.isprintable()
                or (kind, key, version) in registrations
                or versioned.setdefault((kind, key), version is not None)
                != (version is not None)
            ):
                raise ValueError("Choose distinct, printable MCP names")
            registrations[kind, key, version] = node
            if hide:
                hidden.add((kind, key, version))
    if not registrations and any(
        ast.unparse(getattr(decorator, "func", decorator)) in decorators
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        for decorator in node.decorator_list
    ):
        return None
    if not registrations or any(
        ("tool", name) not in versioned for name in names or ()
    ):
        raise ValueError("Select a declared MCP tool or run the application directly")
    return Catalog(path, apps[0], registrations, tuple(names or ()), hidden)
