"""Read Hug's source snapshots and optional stub declarations without importing targets."""

import argparse
import ast
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

from . import _review_changes as changes
from . import _stubs

_SCOPE = (
    "Static review only. No application code ran. Source declarations are facts. "
    "CLI, TUI, native, browser, HTTP and MCP effects are projections. Unknowns include "
    "runtime bindings, actual results, stored data and authorization. Test access separately."
)


def _read(*args):
    cli = Path(sys.executable).with_name(
        "hug.exe" if sys.platform == "win32" else "hug"
    )
    result = subprocess.run(
        [cli, *args, "--json"],
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip())
    return json.loads(result.stdout)


def _shape(node):
    return isinstance(node, ast.AsyncFunctionDef), [
        (None if kind.name == "POSITIONAL_ONLY" else name, kind, optional)
        for name, kind, optional, _ in _stubs.parameters(node)
    ]


def _fixture(path, diagnostics):
    """Read declarations only. Planning and validating adapters is a separate command."""
    from ._fixtures import _ADAPTERS
    from ._fixtures import _read as read_fixture

    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError
        flags = (
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError
            raw = stream.read((1 << 20) + 1)
        if len(raw) > 1 << 20:
            raise ValueError
        data = read_fixture(raw)
        cases = data["cases"]
        if not all(
            isinstance(case, dict) and isinstance(case.get("adapters", []), list)
            for case in cases
        ):
            raise ValueError
        return {
            "digest": changes.fingerprint(data),
            "cases": [
                {
                    "digest": changes.fingerprint(case),
                    "adapters": [
                        key
                        for key in _ADAPTERS
                        if key in case or key in case.get("adapters", [])
                    ],
                }
                for case in cases
            ],
        }
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, RecursionError):
        diagnostics.append(
            f"Cannot inspect {path}. Check for a regular interface fixture up to 1 MiB and run a fixture plan."
        )
        return {"unknown": True}


def _local(snapshot, tree):
    file, name = snapshot["target"].rsplit(":", 1)
    path = Path(file).resolve()
    stub = _stubs.find_stub(path.stem, path)
    signatures = []
    hints = {}
    diagnostics = []
    source = "source"
    stub_digest = None
    stub_binding = None
    stub_location = None
    implementation = _stubs.overloads(tree, name)
    inline = {
        key
        for fn in implementation
        for key, _, _, annotation in _stubs.parameters(fn)
        if annotation is not None
    }
    if stub:
        source = _stubs.provenance(stub)
        try:
            stub_tree = _stubs.parse_stub(stub)
        except (SyntaxError, UnicodeError, RecursionError) as error:
            if source != "adjacent":
                raise
            line = getattr(error, "lineno", None) or 1
            stub_location = {"file": str(Path(file).with_suffix(".pyi")), "line": line}
            diagnostics.append(
                "Could not parse the adjacent stub. Check its syntax and UTF-8 encoding. "
                "Showing source types only."
            )
            source = "source"
            stub = None
    if stub:
        signatures = _stubs.alternatives(stub_tree, name)
        overloads = _stubs.overloads(stub_tree, name)
        if source == "adjacent" and overloads:
            stub_location = {
                "file": str(Path(file).with_suffix(".pyi")),
                "line": overloads[0].lineno,
            }
        stub_binding = _stub_binding(overloads)
        stub_digest = changes.fingerprint(
            [signatures, [isinstance(fn, ast.AsyncFunctionDef) for fn in overloads]]
        )
        if not signatures:
            diagnostics.append("No matching declaration in the selected stub.")
        elif len(implementation) != 1 or any(
            _shape(fn) != _shape(implementation[0]) for fn in overloads
        ):
            diagnostics.append(
                "Stub binding differs from source. Check parameter names, kinds and defaults."
            )
        else:
            declarations = [list(_stubs.parameters(node)) for node in overloads]
            for index, (key, _, _, annotation) in enumerate(
                _stubs.parameters(implementation[0])
            ):
                if key.startswith("_"):
                    continue
                types = {
                    ast.unparse(row[index][3]) if row[index][3] else None
                    for row in declarations
                }
                if annotation is not None:
                    if types - {None, ast.unparse(annotation)}:
                        diagnostics.append(
                            f"{key}: inline annotation takes precedence. "
                            f"The {source} stub spells the annotation differently."
                        )
                elif len(types) == 1:
                    hints[key] = types.pop()
                else:
                    diagnostics.append(
                        f"{key} varies by overload. Review the alternatives."
                    )
        if any(
            key.startswith("_") for fn in overloads for key, *_ in _stubs.parameters(fn)
        ):
            signatures = []
            diagnostics.append("Stub signatures with private parameters withheld.")
    examples = snapshot.pop("examples")
    cases = examples["cases"]
    presentation = snapshot.pop("presentation", None)
    snapshot["doc"] = changes.fingerprint(snapshot.get("doc", ""))
    diagnostics.extend(dict.fromkeys(snapshot["warnings"] + examples["issues"]))
    fields = []
    for field in snapshot["fields"]:
        key = field["name"]
        if key.startswith("_"):
            continue
        annotation = hints.get(key)
        control = field["control"]
        origin = field.get("type_source")
        if not origin and field["type"]:
            if key in inline or "." in key:
                origin = "inline"
            else:
                origin = "default"
        if source == "adjacent":
            # Preserve the same binding and example decisions as plain inspect.
            # Unsupported declarations remain visible as hints only.
            if annotation and field.get("type_source") != "adjacent":
                diagnostics.append(
                    f"{key}: adjacent annotation was not applied. "
                    "Check the declaration, defaults and supported types."
                )
        else:
            control = {
                "float": "number",
                "int": "number",
                "str": "text",
                "bool": "select" if field["required"] else "checkbox",
            }.get(annotation) or control
        named = (
            not field["required"]
            or field["binding"] == "keyword_only"
            or (control or "").startswith("nullable_")
            or control in ("repeatable_text", "repeatable_record")
        )
        fields.append(
            {
                "name": key,
                "control": control,
                "cli": "--" + key.replace("_", "-") if named else key,
                "stub_type": annotation,
                "type_source": origin,
                "type": field["type"],
                "required": field["required"],
                "example": any(key in case["inputs"] for case in cases),
            }
        )
    if source == "override":
        inputs = [field["name"] for field in fields if field["stub_type"]]
        if inputs:
            diagnostics.append(
                f"HUG_STUB_PATH provides hints for {', '.join(inputs)}. "
                "A trusted run may apply these types even when a static control "
                "is unresolved. For disposable checks, unset HUG_STUB_PATH "
                "and use an adjacent .pyi."
            )
    return {
        **changes.declarations(tree, snapshot),
        "snapshot": snapshot,
        "stub": stub_digest,
        "stub_binding": stub_binding,
        "stub_location": stub_location,
        "examples": changes.examples(examples),
        "case_details": changes.case_details(examples),
        "fixture": _fixture(Path(file).with_suffix(f".{name}.hug.json"), diagnostics),
        "settings": changes.settings(presentation),
        "presentation": changes.fingerprint(presentation)
        if presentation is not None
        else None,
        "target": snapshot["target"],
        "line": snapshot["line"],
        "signature": snapshot["signature"],
        "source": source,
        "declarations": signatures,
        "fields": fields,
        "diagnostics": diagnostics,
    }


class _Unavailable(ValueError):
    """No static declaration could be located for the selected symbol."""


def _stub_binding(nodes):
    """Keep redacted defaults and binding decorators comparable without displaying them."""
    return changes.fingerprint(
        [
            [
                isinstance(node, ast.AsyncFunctionDef),
                [ast.dump(item) for item in node.decorator_list],
                [
                    ast.dump(item) if item else None
                    for item in (*node.args.defaults, *node.args.kw_defaults)
                ],
            ]
            for node in nodes
        ]
    )


def _external(target):
    """Look for declarations only, never ask a loader to resolve the package."""
    parts = target.split(".")
    if all(part.isidentifier() for part in parts):
        for split in range(len(parts) - 1, 0, -1):
            module = ".".join(parts[:split])
            name = ".".join(parts[split:])
            path = _stubs.find_stub(module)
            if path is None:
                continue
            tree = _stubs.parse_stub(path)
            declarations = _stubs.alternatives(tree, name)
            owner = name.rpartition(".")[0]
            kind = "method" if owner else "function"
            if not declarations and not owner:
                for init in ("__init__", "__new__"):
                    declarations = _stubs.alternatives(tree, f"{name}.{init}")
                    if declarations:
                        name = f"{name}.{init}"
                        kind = "class"
                        break
            if declarations:
                nodes = _stubs.overloads(tree, name)
                return {
                    "kind": kind,
                    "target": target,
                    "implementation": "unverified",
                    "line": nodes[0].lineno,
                    "stub_binding": _stub_binding(nodes),
                    "declaration": str(path),
                    "source": _stubs.provenance(path),
                    "signature": "",
                    "declarations": declarations,
                    "diagnostics": [
                        "Stub only. Check installation, origin and runtime binding before use."
                    ],
                }
    raise _Unavailable(
        "Select a local function, standard library symbol or qualified stub declaration."
    )


def _library(target):
    from ._library_cli import describe

    try:
        explorer, form = describe(target)
    except ValueError:
        # Stub-only projects can supply a declaration without an installation.
        return _external(target)
    return {
        "target": target,
        "inputs": form["parameters"],
        "line": form.get("line"),
        "declaration": form.get("declaration_module")
        or form.get("defined_in")
        or explorer.module,
        "constructor": form.get("constructor"),
        "receiver_result": form.get("receiver_result"),
        **({"return_type": form["return_type"]} if form.get("return_type") else {}),
        "implementation": explorer.modules[explorer.module]["kind"],
        "origin": form["origin"],
        "revision": form.get("revision"),
        "kind": form.get("kind"),
        "source": form["source"],
        "signature": form["signature"],
        "declarations": form["overloads"],
        "diagnostics": form["diagnostics"]
        + ([form["reason"]] if form["reason"] else []),
    }


def _module(file, tree, targets, recorded):
    layout = _read("inspect", file, "--layout")
    data = _read("inspect", file, "--data")
    storage = {
        f"{field['record']}.{field['name']}": field
        for field in data.get("storage_fields", [])
    }
    exports = [
        stmt
        for stmt in tree.body
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign))
        and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in (
                stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            )
        )
    ]
    return {
        "dependencies": changes.local_dependencies(tree, targets),
        "recorded": recorded,
        "exports": changes.fingerprint([ast.dump(stmt) for stmt in exports]),
        "export_line": exports[0].lineno if exports else None,
        # Plain export lists have their own diagnostic. Retain computed calls.
        "operations": changes.operations(
            stmt
            for stmt in tree.body
            if stmt not in exports
            or any(isinstance(node, ast.Call) for node in ast.walk(stmt))
        ),
        "site": changes.fingerprint(
            [
                ast.dump(stmt.value)
                for stmt in tree.body
                if isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and ast.unparse(stmt.value.func) == "hug.site"
            ]
        ),
        "layout": {key: layout[key] for key in ("layout", "sections")},
        "storage_lines": {
            f"{cls.name}.{stmt.target.id}": stmt.lineno
            for cls in tree.body
            if isinstance(cls, ast.ClassDef)
            for stmt in cls.body
            if isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and f"{cls.name}.{stmt.target.id}" in storage
        },
        "storage": storage,
    }


def review(target, against):
    if target == "." or target.endswith(".py"):
        data = _read("list") if target == "." else _read("inspect", target)
        targets = [item["target"] for item in data["functions"] if item["public"]]
        files = {c["file"] for c in data["classes"]}
        if target != "." and not files and not targets:
            files.add(target)
    elif "." in target and ":" not in target:
        before = json.loads(Path(against).read_bytes()) if against else None
        if against:
            changes.library_baseline(before, target)
        try:
            selected = _library(target)
        except _Unavailable:
            if not against:
                raise
            selected = None
        report = {
            "version": 1,
            "target": target,
            "scope": _SCOPE,
            "items": [selected] if selected else [],
        }
        if against:
            report["comparison"] = changes.compare_library(before["items"][0], selected)
        return report
    else:
        targets, files = [target], set()

    trees = {}
    items = []
    by_file = {}
    recorded = {}

    def load(file):
        if file not in trees:
            source = Path(file).read_bytes()
            trees[file] = ast.parse(source, filename=file)
            recorded[file] = changes.recorded_environment(source)

    for name in targets:
        try:
            snapshot = _read("inspect", name, "--examples", "--presentation")
        except ValueError as exc:
            # Stale presentation references are most useful alongside the rename.
            snapshot = _read("inspect", name, "--examples")
            snapshot["warnings"].append(str(exc))
        file = snapshot["target"].rsplit(":", 1)[0]
        load(file)
        by_file.setdefault(file, {})[snapshot["name"]] = snapshot["target"]
        items.append(_local(snapshot, trees[file]))
    for file in files - trees.keys():
        load(file)
    report = {
        "version": 2,
        "target": target,
        "scope": _SCOPE,
        "items": items,
        "modules": {
            file: _module(file, trees[file], by_file.get(file, {}), recorded[file])
            for file in sorted(trees)
        },
    }
    if against:
        before = json.loads(Path(against).read_bytes())
        if isinstance(before, dict) and before.get("evidence") == "source":
            report["comparison"] = _read("inspect", target, "--against", against)
        else:
            try:
                report["comparison"] = changes.compare(_read, before, report)
            except (KeyError, TypeError, AttributeError) as exc:
                raise ValueError(
                    "Invalid baseline. Save hug review TARGET --json before editing."
                ) from exc
    return report


def _show_types(evidence):
    from ._explorer import type_details

    for line in type_details(evidence):
        print("    " + line)


def _show_steps(operations):
    steps = (operations or {}).get("steps", [])
    for step in steps:
        names = ", ".join(step["calls"])
        if step["kind"] == "conversion":
            names = f"return {step['result_form']}" + (f" · {names}" if names else "")
        if not names:
            continue
        uses = ", ".join(str(steps[i]["line"]) for i in step["depends_on"])
        noun = "line" if len(step["depends_on"]) == 1 else "lines"
        suffix = f" · uses {noun} {uses}" if uses else ""
        print(f"    line {step['line']} · {names}{suffix}")


def _show(report):
    print(report["scope"])
    if report.get("target") == ".":
        print("For a saved script without public definitions, use hug review FILE.py.")
    for file, module in report.get("modules", {}).items():
        if (operations := module.get("operations")) and operations["count"]:
            print(
                f"  {file} (line {operations['line']}) · {operations['count']} module-level calls. Review effects before running."
            )
            _show_steps(operations)
        if module["storage"]:
            print(f"  {file} · declared storage", ", ".join(module["storage"]))
        if module["layout"]["layout"]:
            print(f"  {file} · proposed layout", module["layout"]["layout"])
    for item in report["items"]:
        location = f" (line {item['line']})" if item.get("line") else ""
        print(f"\n{item['target']}{item['signature']}{location}")
        if "implementation" in item:
            print("  Implementation", item["implementation"])
            if item.get("declaration"):
                print("  Declaration", item["declaration"], "·", item["source"])
            if item.get("kind"):
                print("  Callable kind", item["kind"])
            if item.get("constructor"):
                print("  Constructor", item["constructor"])
        print("  Type evidence", item["source"])
        if stub := item.get("stub_location"):
            print(f"  Stub {stub['file']} (line {stub['line']})")
        for signature in item["declarations"]:
            print("   ", signature)
        for parameter in item.get("inputs", []):
            print(f"  Suggested input {parameter['name']} · {parameter['control']}")
            _show_types(parameter)
        if item.get("return_type"):
            print("  Return type evidence")
            _show_types(item["return_type"])
        if "snapshot" in item:
            _show_steps(item.get("operations"))
            snapshot = item["snapshot"]
            print(
                "  Declared result",
                snapshot["return_type"] or "unknown",
                "· executable examples",
                item["examples"]["count"],
            )
            if (fixture := item.get("fixture")) and "cases" in fixture:
                adapters = sorted(
                    {name for case in fixture["cases"] for name in case["adapters"]}
                )
                print(
                    "  Declared interface cases",
                    len(fixture["cases"]),
                    "·",
                    ", ".join(adapters) or "check fixture plan",
                )
            if snapshot.get("authored_surfaces"):
                print("  Declared surfaces", ", ".join(snapshot["authored_surfaces"]))
            if item["providers"]:
                print(
                    "  Provider declaration present. Verify allowed and denied requests."
                )
            if item["selection"]:
                print("  Explicit result selection. Check actual response fields.")
        for note in item["diagnostics"]:
            print("  Review", note)
        for field in item.get("fields", []):
            name = field["name"]
            required = "required" if field["required"] else "optional"
            origin = field.get("type_source")
            evidence = f" · {field['type']} from {origin}" if origin else ""
            example = (
                " · no explicit example in catalog" if field["example"] is False else ""
            )
            print(
                f"  {name} · projected CLI {field['cli']} · TUI/native/web "
                f"{field['control'] or 'unresolved'} · HTTP/MCP {required}{evidence}{example}"
            )
    if "comparison" in report:
        changes = report["comparison"]["changes"]
        print(f"\nReview findings ({len(changes)})")
        # Keep standing unknowns visible without burying edits below them.
        for change in sorted(
            changes, key=lambda c: c.get("evidence", c["kind"]) == "unknown"
        ):
            location = change.get("target", report["target"])
            if change.get("path"):
                location += f" ({change['path']})"
            if change.get("line"):
                location += f" (line {change['line']})"
            evidence = change.get(
                "evidence", "unknown" if change["kind"] == "unknown" else "source"
            )
            parts = (
                location,
                evidence,
                change.get("field"),
                change["kind"].replace("_", " ")
                if change["kind"] != evidence
                else None,
            )
            print(
                " ",
                " · ".join(
                    part if part.isprintable() else repr(part) for part in parts if part
                ),
            )
            message = change["message"]
            print("    " + (message if message.isprintable() else repr(message)))


def main():
    parser = argparse.ArgumentParser(prog="hug review")
    parser.add_argument("target", default=".", nargs="?")
    parser.add_argument("--types", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--against")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = review(args.target, args.against)
    except (
        ValueError,
        OSError,
        SyntaxError,
        RecursionError,
        subprocess.TimeoutExpired,
    ) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        _show(report)


if __name__ == "__main__":
    main()
