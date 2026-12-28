"""Audit an installed Hug explorer. Only --exercise invokes reviewed targets."""

import argparse
import ast
import json
import platform
import sys
from collections import Counter, defaultdict
from pathlib import Path

from hug import _stdlib, _stubs

CALLABLE = {"class", "method", "function", "classmethod", "staticmethod"}
SCALARS = {"str", "int", "float", "bool", "bytes", "None"}


def candidates(nodes, prefix=""):
    """Independent, deliberately broad denominator, even in conditional branches."""
    for node in nodes:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                continue
            decorators = {ast.unparse(d).split(".")[-1] for d in node.decorator_list}
            if decorators.intersection({"property", "setter", "deleter"}):
                continue
            yield prefix + node.name
            if isinstance(node, ast.ClassDef):
                yield from candidates(node.body, prefix + node.name + ".")
        elif isinstance(node, (ast.If, ast.Try, ast.ExceptHandler, ast.With)):
            yield from candidates(ast.iter_child_nodes(node), prefix)


def reference(row):
    if not row["available"]:
        return set()
    origin = row.get("file", row["origin"])
    source = Path(origin) if origin.endswith(".py") else None
    names = set()
    if source:
        names.update(candidates(ast.parse(source.read_bytes()).body))
    stub = _stubs.find_stub(row["name"], source)
    if stub:
        names.update(candidates(_stubs.parse_stub(stub).body))
    return names


def measure(symbols, expected, forms, enabled):
    """Use the same reference set before and after stubs, counting each name once."""
    counts = Counter(symbols=len(symbols), candidates=len(expected))
    missing = set(expected)
    for symbol in symbols:
        kind = symbol["kind"]
        counts[kind] += 1
        if symbol["reason"]:
            counts["read_only"] += 1
        if kind not in CALLABLE:
            continue
        name = symbol["name"]
        missing.discard(name)
        counts["callables"] += 1
        if not symbol["signature"]:
            counts["unresolved"] += 1
            continue
        counts["signatures"] += 1
        if kind == "class":
            counts["constructors"] += 1
        if symbol["overloads"]:
            counts["overloaded"] += 1
        if name in forms:
            counts["forms"] += 1
            if name in enabled:
                counts["enabled_forms"] += 1
        inputs = [p["annotation"] for p in symbol["parameters"]]
        counts["parameters"] += len(inputs)
        counts["annotated_parameters"] += sum(bool(a) for a in inputs)
        # The class name displayed as the constructor result is synthetic.
        result = symbol["returns"] if kind != "class" else ""
        if any(inputs) or result:
            counts["typed"] += 1
            if symbol["source"] != "source":
                counts["stub_typed"] += 1
        else:
            counts["untyped"] += 1
        if any(a and a not in SCALARS for a in inputs):
            counts["complex_inputs"] += 1
        if result and result not in SCALARS:
            counts["complex_outputs"] += 1
    counts["discovered_candidates"] = len(expected) - len(missing)
    return counts, sorted(missing)


def _controls(forms, declarations):
    """Count only descriptions retaining every required input."""
    complete = set()
    enabled = set()
    for form in forms:
        name = form["name"]
        fields = form["parameters"]
        required = {
            p["name"] for p in declarations[name]["parameters"] if p["required"]
        }
        if required <= {p["name"] for p in fields} and all(
            p.get("control") for p in fields
        ):
            complete.add(name)
            if not form["reason"]:
                enabled.add(name)
    return complete, enabled


def audit(explorer):
    inventory = _stdlib.inventory()
    names = {row["name"] for row in inventory}
    listed = names
    if explorer:
        listed = {
            m["name"] for m in explorer.request({"action": "inventory"})["modules"]
        }
    modules = []
    totals = defaultdict(Counter)
    errors = []
    for row in inventory:
        module = row["name"]
        detail = {k: row[k] for k in ("name", "kind", "available", "reason")}
        modules.append(detail)
        try:
            expected = reference(row)
            before = _stdlib.describe(module, use_stubs=False)
            after = _stdlib.describe(module)
            detail["reason"] = after["reason"]
            detail["diagnostics"] = after["diagnostics"]
            detail["unresolved_exports"] = [
                s["name"] for s in after["symbols"] if s["kind"] == "unknown"
            ]
            for label, view in (("source_only", before), ("with_stubs", after)):
                forms, enabled = set(), set()
                if explorer and row["available"]:
                    declarations = {s["name"]: s for s in view["symbols"]}
                    if label == "source_only":
                        from hug._explorer import _form

                        previews = [
                            _form(module, s, declarations) for s in view["symbols"]
                        ]
                    else:
                        page = explorer.request(
                            {"action": "describe", "module": module}
                        )
                        if page.get("error"):
                            errors.append({"name": module, "error": page["error"]})
                        previews = page.get("symbols", [])
                    forms, enabled = _controls(previews, declarations)
                counts, missing = measure(view["symbols"], expected, forms, enabled)
                detail[label] = counts
                if label == "with_stubs":
                    detail["missing_candidates"] = missing
                totals[label].update(counts)
                totals[label + "." + row["kind"]].update(counts)
        except Exception as exc:  # noqa: BLE001 - audit every module despite failures
            # Keep the failed module in the report and make the command fail.
            errors.append({"name": module, "error": f"{type(exc).__name__}: {exc}"})
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "inventory": {
            "top_level": len(sys.stdlib_module_names),
            "missing": sorted(sys.stdlib_module_names - names),
            "missing_from_explorer": sorted(names - listed) if explorer else None,
            "available_listed": sum(
                m["available"] and m["name"] in listed for m in modules
            )
            if explorer
            else None,
            "total": len(inventory),
            "available": sum(m["available"] for m in modules),
            "by_kind": Counter(m["kind"] for m in modules),
            "unclassified": [
                m["name"] for m in modules if not m["available"] and not m["reason"]
            ],
            "available_without_symbols": [
                m["name"] for m in modules if m["available"] and m["reason"]
            ],
        },
        "denominators": {
            "candidates": "Union of public def/class names in source and filtered stubs, including conditional, non-exported and type-only definitions. Excludes private names, properties, inherited members, aliases and dynamic exports unless directly declared.",
            "signatures": "Discovered functions, classes and methods. Class signature requires an explicit constructor.",
            "typed": "Resolved signatures with at least one parameter or return annotation, including Any. Class result excluded.",
            "complex": "Annotated spellings outside str, int, float, bytes, bool and None. No alias expansion.",
            "forms": "Suggested signatures retaining all required inputs with controls for every displayed field. Source-only uses the same form builder. Optional object parameters can use defaults. enabled_forms also requires no read-only reason. Includes zero-input actions. No rendering or runtime guarantee.",
            "availability": "Located built-in, frozen module or file. Does not assert importability. Excludes arbitrary sys.path entries, zip archives, linked files and dynamic submodules.",
        },
        "forms_measured": explorer is not None,
        "totals": totals,
        "modules": modules,
        "errors": errors,
    }


def exercise(explorer):
    """Fixed data-only examples. Never infer execution from inventory or stubs."""
    date = {"year": "2024", "month": "2", "day": "29"}
    cases = [
        ("math", "sqrt", {"x": "144"}, 12.0),
        ("calendar", "isleap", {"year": "2024"}, True),
        ("statistics", "mean", {"data": "[10,20,30]"}, 20),
        ("textwrap", "fill", {"text": "red blue", "width": "4"}, "red\nblue"),
        ("json", "loads", {"s": '{"a":[1,2]}'}, {"a": [1, 2]}),
        ("datetime", "date", date, "2024-02-29"),
        (
            "datetime",
            "date.isoformat",
            {"new." + k: v for k, v in date.items()},
            "2024-02-29",
        ),
        ("collections", "Counter", {"iterable": '["a","b","a"]'}, {"a": 2, "b": 1}),
        ("pathlib", "PurePath", {"args": '["a","b"]'}, str(Path("a", "b"))),
        ("pathlib", "PurePath.parts", {"new.args": '["a","b"]'}, ["a", "b"]),
        ("pathlib", "PurePath.as_posix", {"new.args": '["a","b"]'}, "a/b"),
        (
            "itertools",
            "combinations",
            {"iterable": "[1,2,3]", "r": "2"},
            [[1, 2], [1, 3], [2, 3]],
        ),
    ]
    outcomes = []
    for module, symbol, values, expected in cases:
        page = explorer.request({"action": "describe", "module": module})
        reply = (
            page
            if "error" in page
            else explorer.request(
                {"action": "run", "module": module, "symbol": symbol, "values": values}
            )
        )
        actual = reply.get("result")
        passed = (
            type(actual) is type(expected)
            and actual == expected
            and not reply.get("truncated")
        )
        outcomes.append(
            {
                "name": f"{module}.{symbol}",
                "passed": passed,
                "expected": expected,
                "actual": actual,
                "error": reply.get("error"),
            }
        )
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exercise", action="store_true", help="run reviewed examples")
    mode.add_argument("--static-only", action="store_true", help="skip explorer forms")
    args = parser.parse_args()
    explorer = None
    if not args.static_only:
        from hug._explorer import Explorer

        explorer = Explorer("stdlib")
    report = audit(explorer)
    report["execution"] = exercise(explorer) if args.exercise else []
    json.dump(report, sys.stdout, sort_keys=True, indent=2)
    print()
    return int(
        bool(
            report["errors"]
            or any(not case["passed"] for case in report["execution"])
            or report["inventory"]["missing_from_explorer"]
            or report["inventory"]["missing"]
            or report["inventory"]["unclassified"]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
