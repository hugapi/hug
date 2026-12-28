"""Compare saved static reviews. Only current discovery can select files to read."""

import ast
import hashlib
import json
import tempfile
from pathlib import Path


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def declarations(tree, snapshot):
    """Supplement recognized surfaces without publishing decorator arguments."""
    result = {"registrations": [], "providers": [], "selection": [], "page": None}
    surfaces = snapshot.get("authored_surfaces", [])
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != snapshot["name"] or node.lineno != snapshot["line"]:
            continue
        result["operations"] = operations(node.body)
        for call in node.decorator_list:
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            if not (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "hug"
                and func.attr in surfaces
            ):
                continue
            index = len(result["registrations"])
            options = []
            for keyword in call.keywords:
                if keyword.arg == "provide":
                    result["providers"].append(
                        fingerprint([index, ast.dump(keyword.value)])
                    )
                elif keyword.arg == "include":
                    result["selection"].append(
                        fingerprint([index, ast.dump(keyword.value)])
                    )
                else:
                    options.append(ast.dump(keyword))
            result["registrations"].append(
                {
                    "surface": func.attr,
                    "arguments": fingerprint(
                        [[ast.dump(arg) for arg in call.args], options]
                    ),
                }
            )
            if func.attr == "page":
                result["page"] = fingerprint([ast.dump(stmt) for stmt in node.body])
    return result


def examples(data):
    # Doctest IDs include source lines. Moving a function is not a case edit.
    cases = [
        {k: v for k, v in case.items() if k not in ("id", "line")}
        for case in data["cases"]
    ]
    return {
        "count": len(cases),
        "issues": len(data["issues"]),
        "digest": fingerprint(cases),
    }


def _index(report):
    if not isinstance(report["items"], list) or not isinstance(report["modules"], dict):
        raise TypeError("Invalid review. Save hug review TARGET --json before editing.")
    items = {}
    for item in report["items"]:
        name = item["target"]
        if (
            name in items
            or name.rsplit(":", 1)[0] not in report["modules"]
            or item["snapshot"]["evidence"] != "source"
            or item["snapshot"]["version"] != 1
            or name != item["snapshot"]["target"]
            or not isinstance(item["line"], int)
            or not name.isprintable()
        ):
            raise ValueError("Invalid or duplicate review target.")
        items[name] = item
    return items


def _source_diff(read, old, new):
    # Use Hug's offline comparison on the exact snapshots already reviewed.
    with tempfile.TemporaryDirectory() as folder:
        paths = [Path(folder) / name for name in ("before.json", "after.json")]
        for path, item in zip(paths, (old, new)):
            path.write_text(json.dumps(item["snapshot"]), encoding="utf-8")
        return read("diff", *paths)["changes"]


_CHECKS = {
    "signature": "Public signature changed. Check positional callers.",
    "stub": "Stub declarations changed. Check overloads and source binding.",
    "source": "Type evidence origin changed. Check the selected stub.",
    "registrations": "Registration arguments changed. Check routes and adapter names.",
    "providers": "Provider declaration changed. Test allowed and denied requests.",
    "selection": "Result selection changed. Verify public response fields.",
    "page": "Page body changed. Review layout, actions and access.",
    "examples": "Executable examples changed. Check inputs and expected results.",
}


def _projection(field):
    if field is None:
        return "absent"
    required = "required" if field["required"] else "optional"
    kind = field["type"] or field["stub_type"] or "unknown"
    return (
        f"CLI {field['cli']}, TUI/native/web {field['control'] or 'unknown'}, "
        f"HTTP/MCP {kind} {required}"
    )


def compare(read, before, after):
    if before["version"] != 2 or before["target"] != after["target"]:
        raise ValueError(
            "Save a version 2 review for the same target with hug review TARGET --json."
        )
    previous, current = _index(before), _index(after)
    changes = []

    def add(kind, message, *, evidence="source", field=None):
        changes.append(
            {
                "target": target,
                "line": line,
                "kind": kind,
                "field": field,
                "evidence": evidence,
                "message": message,
                "review": True,
            }
        )

    for target in sorted(previous.keys() | current.keys()):
        old, new = previous.get(target), current.get(target)
        line = (new or old)["line"]
        if old is None:
            add("function_added", "Public function added. Check intended exposure.")
            continue
        if new is None:
            add(
                "function_removed",
                "Function no longer discovered. Check callers and exports.",
            )
            continue
        for change in _source_diff(read, old, new):
            evidence = "unknown" if change["kind"] == "unknown" else "source"
            changes.append(dict(change, target=target, line=line, evidence=evidence))
        if "operations" in old:
            operation_changes(old["operations"], new.get("operations"), add)
        for key, message in _CHECKS.items():
            if old[key] != new[key]:
                if key == "stub" and (stub := new.get("stub_location")):
                    message += f" See {stub['file']} (line {stub['line']})."
                add(key, message)
        if old["presentation"] is None or new["presentation"] is None:
            add(
                "presentation",
                "Could not compare form presentation. Check the override file.",
                evidence="unknown",
            )
        elif old["presentation"] != new["presentation"]:
            add(
                "presentation",
                "Form presentation changed. Check labels and keyboard order.",
                evidence="projection",
            )
        left, right = ({f["name"]: f for f in item["fields"]} for item in (old, new))
        for name in sorted(left.keys() | right.keys()):
            was, now = _projection(left.get(name)), _projection(right.get(name))
            if was != now:
                add("interfaces", f"{was} → {now}", field=name, evidence="projection")

    for target in sorted(before["modules"].keys() | after["modules"].keys()):
        line = None
        old, new = (report["modules"].get(target, {}) for report in (before, after))
        if "operations" in old:
            line = (new.get("operations") or old.get("operations") or {}).get("line")
            operation_changes(old["operations"], new.get("operations"), add)
            line = None
        if old and new and old["site"] != new["site"]:
            add("site", "Site declaration changed. Review navigation and page links.")
        if old.get("layout") != new.get("layout"):
            add(
                "layout", "Check proposed layout and navigation.", evidence="projection"
            )
        left, right = (m.get("storage", {}) for m in (old, new))
        for name in sorted(left.keys() | right.keys()):
            if left.get(name) != right.get(name):
                add(
                    "storage",
                    "Stored field declaration changed. Check existing records and migration.",
                    field=name,
                )
    return {"changes": changes, "review": any(c["review"] for c in changes)}


def operations(statements):
    """Summarize Python call sites without serializing arguments or private names."""
    calls = []
    imports = []
    returns = []
    for statement in statements:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for node in ast.walk(statement):
            if isinstance(node, ast.Call):
                calls.append(node)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                imports.append(ast.dump(node))
            elif isinstance(node, ast.Return):
                returns.append(ast.dump(node))
    if not calls:
        return None
    return {
        "line": min(call.lineno for call in calls),
        "count": len(calls),
        "imports": fingerprint(imports),
        "calls": fingerprint([ast.dump(call) for call in calls]),
        "result": fingerprint(returns),
    }


def operation_changes(old, new, add):
    if old is None and new is None:
        return
    for key, kind, message in (
        (
            "imports",
            "library_import",
            "Library imports changed. Check the installed origin and version.",
        ),
        (
            "calls",
            "operations",
            "Python calls or inputs changed. Review the order and effects before replay.",
        ),
        (
            "result",
            "conversion",
            "Return expression changed. Check the result shape across interfaces.",
        ),
    ):
        if (old or {}).get(key) != (new or {}).get(key):
            add(kind, message)


def library_baseline(before, target):
    """Compare evidence already obtained from the currently selected target."""
    items = before.get("items") if isinstance(before, dict) else None
    if not (
        isinstance(items, list)
        and len(items) == 1
        and isinstance(items[0], dict)
        and before.get("version") == 1
        and items[0].get("target") == target
        and "implementation" in items[0]
    ):
        raise ValueError(
            "Save a library review for the same target with hug review TARGET --json."
        )


def compare_library(old, after):
    if after is None:
        return {
            "review": True,
            "changes": [
                {
                    "target": old["target"],
                    "kind": "availability",
                    "evidence": "unknown",
                    "message": "Cannot resolve this selection now. Check the environment, spelling and available methods before adapting it again.",
                    "review": True,
                }
            ],
        }
    changes = []
    for key, message in (
        ("source", "Type evidence changed. Check the selected source or stub."),
        (
            "constructor",
            "Constructor origin changed. Check initialization and cleanup.",
        ),
        (
            "receiver_result",
            "Receiver projection changed. Check mutation and returned fields.",
        ),
        ("return_type", "Return type evidence changed. Check result conversions."),
        (
            "origin",
            "Library origin changed. Review the selected installation before trusting it.",
        ),
        (
            "revision",
            "Library files changed. Check the installed version and rerun examples.",
        ),
        (
            "implementation",
            "Implementation evidence changed. Check whether the callable is installed.",
        ),
        ("kind", "Callable kind changed. Check constructor and method binding."),
        ("signature", "Library signature changed. Check callers and saved wrappers."),
        (
            "declarations",
            "Stub or overload evidence changed. Review the selected signature.",
        ),
        ("inputs", "Input descriptions changed. Check generated conversions."),
        ("diagnostics", "Availability or diagnostics changed. Inspect before running."),
    ):
        if old.get(key) != after.get(key):
            changes.append(
                {
                    "target": after["target"],
                    "line": after.get("line"),
                    "kind": key,
                    "evidence": "projection",
                    "message": message,
                    "review": True,
                }
            )
    return {"changes": changes, "review": bool(changes)}
