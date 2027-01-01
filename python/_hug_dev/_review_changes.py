"""Compare saved static reviews. Only current discovery can select files to read."""

import ast
import copy
import hashlib
import json
import tempfile
from difflib import SequenceMatcher
from itertools import zip_longest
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


def recorded_environment(source):
    """Keep generated header notes separate from evidence about the installation."""
    notes = []
    for line, raw in enumerate(source.splitlines(), 1):
        text = raw.strip()
        if not text:
            continue
        if not text.startswith(b"#"):
            break
        if (
            text.startswith(
                (
                    b"# Recorded with Python ",
                    b"# Adapted from ",
                    b"# Library signature ",
                )
            )
            or (
                text.startswith(b"# Provide ")
                and text.endswith(b"Distribution version unknown.")
            )
            or (b" provided by " in text and b"==" in text)
        ):
            notes.append({"line": line, "digest": hashlib.sha256(text).hexdigest()})
    return notes


def _statement_digest(statement):
    # Compare the header of a compound statement independently of its children.
    header = copy.copy(statement)
    for field in ("body", "orelse", "finalbody", "handlers", "cases"):
        if hasattr(header, field):
            setattr(header, field, [])
    return fingerprint(ast.dump(header))


def local_dependencies(tree, targets):
    """Follow simple module bindings from public bodies without publishing helper names."""
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    bindings = {name: node for name, node in functions.items() if name not in targets}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            for var in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(var, ast.Name):
                    bindings[var.id] = node

    def references(node):
        local = {
            item.arg if isinstance(item, ast.arg) else item.id
            for item in ast.walk(node)
            if isinstance(item, ast.arg)
            or isinstance(item, ast.Name)
            and isinstance(item.ctx, ast.Store)
        }
        uses = {}
        for item in ast.walk(node):
            if (
                isinstance(item, ast.Name)
                and isinstance(item.ctx, ast.Load)
                and item.id in bindings
                and item.id not in local
            ):
                uses.setdefault(item.id, item.lineno)
        return uses

    result = {}
    edges = {}
    for name, target in targets.items():
        if name not in functions:
            continue
        pending = references(functions[name])
        seen = set()
        while pending:
            key, line = pending.popitem()
            seen.add(key)
            node = bindings[key]
            if key not in edges:
                edges[key] = references(node)
                result[fingerprint(key)] = {
                    "line": node.lineno,
                    "digest": fingerprint(ast.dump(node)),
                    "users": {},
                    "statements": [
                        [stmt.lineno, _statement_digest(stmt)]
                        for stmt in ast.walk(node)
                        if isinstance(stmt, ast.stmt)
                    ],
                }
            result[fingerprint(key)]["users"][target] = line
            for child in edges[key]:
                if child not in seen:
                    pending.setdefault(child, line)
    return result


def _dependency_changes(old, new, existing, add, reported):
    if "dependencies" not in old or "dependencies" not in new:
        return
    old, new = old["dependencies"], new["dependencies"]
    for key in sorted(old.keys() - new.keys()):
        was = old[key]
        for user in sorted(was["users"].keys() & existing):
            add(
                "dependency",
                "Local dependency no longer traced from this function. Check the baseline definition and current bindings.",
                at=was["line"],
                evidence="projection",
                owner=user,
            )
    for key, now in new.items():
        was = old.get(key)
        if not was:
            for user, line in now["users"].items():
                if user in existing:
                    add(
                        "dependency",
                        f"Newly traced to the local definition on line {now['line']}. Check its binding and effects.",
                        at=line,
                        evidence="projection",
                        owner=user,
                    )
            continue
        if was["digest"] == now["digest"]:
            continue
        # A compound statement can contain a single consequential edit.
        # Fall back to the definition for structural changes and deletions.
        location = now["line"]
        previous = {digest for _, digest in was["statements"]}
        for line, digest in now["statements"]:
            if digest not in previous:
                location = line
                break
        if location not in reported:
            add(
                "helper",
                "Local definition changed. Check its result and effects.",
                at=location,
            )
        for user, line in now["users"].items():
            add(
                "dependency",
                f"May use the definition changed on line {location}. Check this function’s results and effects.",
                at=line,
                evidence="projection",
                owner=user,
            )


def settings(presentation):
    if presentation is None:
        return {}
    settings = {
        key: fingerprint(presentation[key]) for key in presentation if key != "fields"
    }
    for name, options in presentation.get("fields", {}).items():
        for option, value in options.items():
            settings[f"fields.{name}.{option}"] = fingerprint(value)
    return settings


def _presentation(old, new):
    if "settings" not in old:
        return "Form presentation changed. Check labels and keyboard order."
    left, right = old["settings"], new["settings"]
    changed = [
        key
        for key in sorted(left.keys() | right.keys())
        if left.get(key) != right.get(key)
    ]
    file, name = new["target"].rsplit(":", 1)
    path = Path(file).with_suffix(".hug.toml")
    detail = ", ".join(changed) or "check inferred defaults"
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


def case_details(data):
    # Only companion IDs are stable references. Python case IDs embed line numbers.
    return [
        {
            "source": case["source"],
            "line": case["line"],
            "inputs": fingerprint(case["inputs"]),
            "expectation": fingerprint(case["expectation"]),
            "identity": fingerprint(
                [
                    case.get("name"),
                    case["id"] if case["source"] == "companion" else None,
                ]
            ),
        }
        for case in data["cases"]
    ]


def _case_edits(left, right):
    """Align unchanged cases before describing insertions and removals."""

    def keys(cases):
        return [
            tuple(
                case.get(k)
                for k in ("digest", "source", "identity", "inputs", "expectation")
            )
            for case in cases
        ]

    for tag, a, b, start, end in SequenceMatcher(
        None, keys(left), keys(right)
    ).get_opcodes():
        if tag != "equal":
            for offset, (was, now) in enumerate(
                zip_longest(left[a:b], right[start:end], fillvalue={})
            ):
                yield (start if now else a) + offset, was, now


def _examples(old, new, add):
    changed = False
    left, right = old.get("case_details", []), new["case_details"]
    if "case_details" in old:
        for index, before, after in _case_edits(left, right):
            changed = True
            if before and after:
                parts = [
                    key
                    for key in ("source", "identity", "inputs", "expectation")
                    if before[key] != after[key]
                ]
                message = "Example " + ", ".join(parts) + " changed"
            else:
                message = (
                    "Example added"
                    if after
                    else "Example no longer recognized at baseline location"
                )
            case = after or before
            if case["source"] == "companion":
                path, name = new["target"].rsplit(":", 1)
                path = Path(path).with_suffix(f".{name}.examples.json")
                message += f". Check case {index + 1} in the reviewed catalog."
                add("examples", message, path=path)
            else:
                add(
                    "examples", message + ". Review the declared case.", at=case["line"]
                )
    if not changed and old["examples"] != new["examples"]:
        add(
            "examples",
            "Executable examples changed. Check inputs and expected results.",
        )


def _fixture_changes(old, new, add):
    from ._fixtures import _ADAPTERS

    if "fixture" not in old:
        return
    before, after = old["fixture"] or {}, new["fixture"] or {}
    file, name = new["target"].rsplit(":", 1)
    path = Path(file).with_suffix(f".{name}.hug.json")
    if before.get("unknown") or after.get("unknown"):
        add(
            "fixture",
            "Could not compare interface cases. Check the fixture plan.",
            evidence="unknown",
            path=path,
        )
    elif before != after:
        left, right = before.get("cases", []), after.get("cases", [])
        detail = ""
        for index, was, now in _case_edits(left, right):
            i = index + 1
            if not now:
                detail = f" Baseline case {i} removed."
            else:
                adapters = ", ".join(now["adapters"])
                detail = f" Check case {i}" + (f" ({adapters})." if adapters else ".")
            removed = [
                key
                for key in _ADAPTERS
                if key in was.get("adapters", []) and key not in now.get("adapters", [])
            ]
            if removed:
                detail += " Check lost coverage for " + ", ".join(removed) + "."
            break
        add(
            "fixture",
            "Interface fixture changed."
            + detail
            + " Review inputs, expectations and adapter coverage.",
            path=path,
        )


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

    def add(
        kind, message, *, evidence="source", field=None, at=None, owner=None, path=None
    ):
        if at is not None and type(at) is not int:
            raise TypeError("Invalid baseline line.")
        changes.append(
            {
                "target": owner or target,
                "line": None if path else line if at is None else at,
                **({"path": str(path)} if path else {}),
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
        _examples(old, new, add)
        _fixture_changes(old, new, add)
        for key, message in _CHECKS.items():
            binding_changed = (
                key == "stub"
                and "stub_binding" in old
                and old["stub_binding"] != new["stub_binding"]
            )
            if old[key] != new[key] or binding_changed:
                if binding_changed and old[key] == new[key]:
                    message = "Stub defaults or decorators changed. Review binding before using the wrapper."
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

    existing = previous.keys() & current.keys()
    for target in sorted(before["modules"].keys() | after["modules"].keys()):
        line = None
        old, new = (report["modules"].get(target, {}) for report in (before, after))
        if old and new and "recorded" in old:
            for before_note, after_note in zip_longest(
                old["recorded"], new["recorded"], fillvalue={}
            ):
                if before_note.get("digest") != after_note.get("digest"):
                    add(
                        "recorded",
                        "Recorded environment or adapter comment changed. Verify the selected library separately."
                        if after_note
                        else "Recorded environment or adapter comment removed at the baseline line. Verify the selected library separately.",
                        at=(after_note or before_note)["line"],
                    )
                    break
        if "operations" in old:
            line = (new.get("operations") or old.get("operations") or {}).get("line")
            operation_changes(old["operations"], new.get("operations"), add)
            line = None
        _dependency_changes(
            old,
            new,
            existing,
            add,
            {
                c["line"]
                for c in changes
                if c["target"] == target and c["kind"] == "operations"
            },
        )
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
            if (change["evidence"] == "source" or change["kind"] == "dependency")
            and change["kind"] not in ("examples", "site", "fixture")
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


def _result_form(value):
    """Describe syntax only. No argument, key or returned literal belongs in the report."""
    if isinstance(value, (ast.List, ast.Tuple)):
        kind = "list" if isinstance(value, ast.List) else "tuple"
        if any(isinstance(item, ast.Starred) for item in value.elts):
            return f"{kind} with unpacking"
        count = len(value.elts)
        return f"{kind} with {count} {'item' if count == 1 else 'items'}"
    return {
        ast.Dict: "dictionary",
        ast.Attribute: "attribute",
        ast.Subscript: "selection",
        ast.Call: "call",
        ast.Name: "reference",
    }.get(type(value), "expression")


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
                **(
                    {"result_form": _result_form(statement.value)}
                    if kind == "conversion"
                    else {}
                ),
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
                "conversion": f"Return expression changed ({step.get('result_form', 'expression')}). Check the result shape across interfaces.",
                "replay_stop": "SystemExit added or edited. Check which calls may still run.",
                "operations": "Statement changed. Review inputs, order and effects before replay.",
            }[kind]
            if step["calls"]:
                message += " Check " + ", ".join(step["calls"]) + "."
            add(kind, message, at=step["line"])
        elif index in affected or affected.intersection(step["depends_on"]):
            affected.add(index)
            uses = ", ".join(step["calls"]) or (
                "the returned result"
                if step["kind"] == "conversion"
                else "this statement"
            )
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
        (
            "declaration",
            "Declaration location changed. Check the selected module or stub.",
        ),
        (
            "stub_binding",
            "Stub defaults, decorators or async binding changed. Check wrapper arguments and invocation.",
        ),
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
        if key == "stub_binding" and (key not in old or key not in after):
            continue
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
