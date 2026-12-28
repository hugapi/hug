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
    result["locations"] = {"registrations": [], "providers": [], "selection": []}
    surfaces = snapshot.get("authored_surfaces", [])
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != snapshot["name"] or node.lineno != snapshot["line"]:
            continue
        result["operations"] = operations(node.body, module=tree.body)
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
            result["locations"]["registrations"].append(call.lineno)
            options = []
            for keyword in call.keywords:
                if keyword.arg == "provide":
                    result["locations"]["providers"].append(keyword.lineno)
                    result["providers"].append(
                        fingerprint([index, ast.dump(keyword.value)])
                    )
                elif keyword.arg == "include":
                    result["locations"]["selection"].append(keyword.lineno)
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


def settings(presentation):
    if presentation is None:
        return {}
    settings = {
        key: fingerprint(presentation[key])
        for key in ("button", "order")
        if key in presentation
    }
    for name, options in presentation.get("fields", {}).items():
        for option, value in options.items():
            settings[f"fields.{name}.{option}"] = fingerprint(value)
    return settings


def _presentation(old, new):
    if "settings" not in old:
        return "Form presentation changed. Check labels and keyboard order."
    left, right = old["settings"], new["settings"]
    changed = [key for key in sorted(right) if left.get(key) != right[key]]
    file, name = new["target"].rsplit(":", 1)
    path = Path(file).with_suffix(".hug.toml")
    detail = ", ".join(changed) or "removed field settings"
    return f"Form presentation changed. Check {path} [{name}] and inferred settings ({detail})."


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
    kind = (
        field["type"] or (field["stub_type"] if field["control"] else None) or "unknown"
    )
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

    def add(kind, message, *, evidence="source", field=None, at=None):
        changes.append(
            {
                "target": target,
                "line": line if at is None else at,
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
            add(
                "function_added",
                "Newly discovered public function. Check exports and selected HTTP/MCP interfaces.",
            )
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
                at = None
                if lines := new.get("locations", {}).get(key):
                    for index, value in enumerate(new[key]):
                        if index >= len(old[key]) or old[key][index] != value:
                            at = lines[index]
                            break
                add(key, message, at=at)
        if old["presentation"] is None or new["presentation"] is None:
            add(
                "presentation",
                "Could not compare form presentation. Check the override file.",
                evidence="unknown",
            )
        elif old["presentation"] != new["presentation"]:
            add(
                "presentation",
                _presentation(old, new),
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
        if old and new and "exports" in old and old["exports"] != new["exports"]:
            add(
                "exports",
                "__all__ changed. Check public discovery and any MCP tool selection before restarting.",
                at=new.get("export_line") or old.get("export_line"),
            )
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
                    at=new.get("storage_lines", {}).get(name)
                    or old.get("storage_lines", {}).get(name),
                )
    _callers(previous, current, changes, after["modules"])
    return {"changes": changes, "review": any(c["review"] for c in changes)}


def _callers(previous, current, changes, modules):
    """Match current call spellings to reviewed functions, without resolving imports."""
    from collections import defaultdict, deque

    symbols = {}
    for target in previous.keys() | current.keys():
        file, name = target.rsplit(":", 1)
        module = ".".join(Path(file).with_suffix("").parts).removesuffix(".__init__")
        symbols[f"{module}.{name}"] = target
    callers = defaultdict(set)
    for target, item in {**modules, **current}.items():
        file = target.rsplit(":", 1)[0]
        for step in (item.get("operations") or {}).get("steps", []):
            for name in step["calls"]:
                callee = symbols.get(name) if "." in name else f"{file}:{name}"
                if callee and callee != target:
                    callers[callee].add((target, step["line"]))

    pending = deque(
        dict.fromkeys(
            change["target"]
            for change in changes
            if change["evidence"] == "source"
            and change["kind"] not in ("examples", "site")
        )
    )
    seen = set(pending)
    while pending:
        callee = pending.popleft()
        for target, line in sorted(callers[callee]):
            changes.append(
                {
                    "target": target,
                    "line": line,
                    "kind": "caller",
                    "field": None,
                    "evidence": "projection",
                    "review": True,
                    "message": f"Possible caller of {callee}. Check arguments and handling of the result.",
                }
            )
            if target not in seen:
                pending.append(target)
                seen.add(target)


def _call_name(expr, imports):
    """Recognize dotted references without copying receivers, subscripts or literals."""
    if isinstance(expr, ast.Name):
        return imports.get(expr.id, expr.id)
    if isinstance(expr, ast.Attribute):
        base = _call_name(expr.value, imports)
        return f"{base}.{expr.attr}" if base else f".{expr.attr}"
    return ""


def _imports(statement):
    for alias in statement.names:
        if isinstance(statement, ast.ImportFrom):
            yield (
                alias.asname or alias.name,
                "." * statement.level + (statement.module or "") + "." + alias.name,
            )
        elif alias.asname:
            yield alias.asname, alias.name
        else:
            root = alias.name.partition(".")[0]
            yield root, root


def operations(statements, *, module=()):
    """Track simple statement dependencies by index, never by argument value."""
    imports = {}
    for stmt in module:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            imports.update(_imports(stmt))
    bindings = {}
    steps = []
    calls = []
    declarations = []
    returns = []
    for statement in statements:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(statement, ast.Expr) and isinstance(
            statement.value, ast.Constant
        ):
            continue
        needs = set()
        names = []
        writes = set()
        kind = "operations"
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            kind = "library_import"
            aliases = dict(_imports(statement))
            writes.update(aliases)
            imports.update(aliases)
        elif isinstance(statement, ast.Return):
            kind = "conversion"
        elif (
            isinstance(statement, ast.Raise)
            and isinstance(statement.exc, ast.Call)
            and _call_name(statement.exc.func, imports)
            in ("SystemExit", "builtins.SystemExit")
        ):
            kind = "replay_stop"
        for node in ast.walk(statement):
            if isinstance(node, ast.Call):
                calls.append(node)
                name = _call_name(node.func, imports)
                if name and not any(part.startswith("_") for part in name.split(".")):
                    names.append(name)
                elif isinstance(
                    node.func, ast.Attribute
                ) and not node.func.attr.startswith("_"):
                    names.append("." + node.func.attr)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                declarations.append(ast.dump(node))
            elif isinstance(node, ast.Return):
                returns.append(ast.dump(node))
            elif isinstance(node, ast.Name):
                if isinstance(node.ctx, ast.Store):
                    writes.add(node.id)
                elif node.id in bindings:
                    needs.add(bindings[node.id])
        for name in writes:
            bindings[name] = len(steps)
            if kind != "library_import":
                imports.pop(name, None)
        steps.append(
            {
                "line": statement.lineno,
                "kind": kind,
                "digest": fingerprint(ast.dump(statement)),
                "calls": names,
                "depends_on": sorted(needs),
            }
        )
    if not calls and not returns and not declarations:
        return None
    return {
        "line": min(call.lineno for call in calls) if calls else steps[0]["line"],
        "count": len(calls),
        "imports": fingerprint(declarations),
        "calls": fingerprint([ast.dump(call) for call in calls]),
        "result": fingerprint(returns),
        "steps": steps,
    }


def _step_changes(old, new, add):
    from difflib import SequenceMatcher

    previous = [step["digest"] for step in old]
    current = [step["digest"] for step in new]
    affected = set()
    edited = set()
    matches = {}
    for tag, a, b, start, end in SequenceMatcher(None, previous, current).get_opcodes():
        if tag == "equal":
            matches.update(zip(range(a, b), range(start, end)))
            continue
        for offset, step in enumerate(old[a:b]):
            if type(step["line"]) is not int:
                raise TypeError("Invalid baseline line.")
            if step["kind"] == "replay_stop":
                add(
                    "replay_stop",
                    "SystemExit changed or removed at the baseline line. Later calls may now run. Check destinations and effects before replay.",
                    at=step["line"],
                )
            elif offset >= end - start:
                add(
                    "operations",
                    "Statement removed at the baseline line. Check later uses and effects.",
                    at=step["line"],
                )
        edited.update(range(start, end))
    for previous_index, index in matches.items():
        before = old[previous_index]
        mapped = [matches.get(i) for i in before["depends_on"]]
        if mapped != new[index]["depends_on"] or before["calls"] != new[index]["calls"]:
            affected.add(index)
    for index, step in enumerate(new):
        if index in edited:
            affected.add(index)
            kind = step["kind"]
            message = {
                "library_import": "Library imports changed. Check the installed origin and version.",
                "conversion": "Return expression changed. Check the result shape across interfaces.",
                "replay_stop": "SystemExit added or edited. Check which calls may still run.",
                "operations": "Statement changed. Review inputs, order and effects before replay.",
            }[kind]
            if step["calls"]:
                message += " Check " + ", ".join(step["calls"]) + "."
            add(kind, message, at=step["line"])
        elif index in affected or affected.intersection(step["depends_on"]):
            affected.add(index)
            uses = ", ".join(step["calls"]) or "this statement"
            add(
                "dependent",
                f"Check {uses} for changes to earlier results.",
                evidence="projection",
                at=step["line"],
            )


def operation_changes(old, new, add):
    if old is None and new is None:
        return
    if all(item is None or "steps" in item for item in (old, new)):
        _step_changes((old or {}).get("steps", []), (new or {}).get("steps", []), add)
        return
    # Older version 2 baselines have only aggregate fingerprints.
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
