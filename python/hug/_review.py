"""Read Hug's source snapshots and optional stub declarations without importing targets."""

import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

from . import _stubs

_SCOPE = (
    "Static review only. No application code ran. Controls and request fields are "
    "projections. Verify runtime bindings, providers, storage and access separately."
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


def _local(snapshot):
    file, name = snapshot["target"].rsplit(":", 1)
    path = Path(file).resolve()
    stub = _stubs.find_stub(path.stem, path)
    signatures = []
    hints = {}
    diagnostics = []
    source = "source"
    if stub:
        source = _stubs.provenance(stub)
        tree = _stubs.parse_stub(stub)
        signatures = _stubs.alternatives(tree, name)
        implementation = _stubs.overloads(ast.parse(path.read_bytes()), name)
        if not signatures:
            diagnostics.append("No matching declaration in the selected stub.")
        elif len(implementation) != 1 or any(
            _shape(fn) != _shape(implementation[0])
            for fn in _stubs.overloads(tree, name)
        ):
            diagnostics.append(
                "Stub binding differs from source. Check parameter names, kinds and defaults."
            )
        else:
            declarations = [
                list(_stubs.parameters(node)) for node in _stubs.overloads(tree, name)
            ]
            for index, (key, _, _, annotation) in enumerate(
                _stubs.parameters(implementation[0])
            ):
                if annotation is not None:
                    continue
                types = {
                    ast.unparse(row[index][3]) if row[index][3] else None
                    for row in declarations
                }
                if len(types) == 1:
                    hints[key] = types.pop()
                else:
                    diagnostics.append(
                        f"{key} varies by overload. Review the alternatives."
                    )
    cases = snapshot.get("examples", {}).get("cases", [])
    fields = []
    for field in snapshot["fields"]:
        key = field["name"]
        if key.startswith("_"):
            continue
        annotation = hints.get(key)
        control = {
            "float": "number",
            "int": "number",
            "str": "text",
            "bool": "checkbox",
        }.get(annotation) or field["control"]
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
                "type": field["type"],
                "required": field["required"],
                "example": any(key in case["inputs"] for case in cases)
                if "examples" in snapshot
                else None,
            }
        )
    return {
        "target": snapshot["target"],
        "line": snapshot["line"],
        "signature": snapshot["signature"],
        "source": source,
        "declarations": signatures,
        "fields": fields,
        "diagnostics": diagnostics,
    }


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
            declarations = _stubs.alternatives(_stubs.parse_stub(path), name)
            if declarations:
                return {
                    "target": target,
                    "implementation": "unverified",
                    "source": _stubs.provenance(path),
                    "signature": "",
                    "declarations": declarations,
                    "diagnostics": [
                        "Stub only. Check installation, origin and runtime binding before use."
                    ],
                }
    raise ValueError(
        "Select a local function, standard library symbol or qualified stub declaration."
    )


def _library(target):
    from ._explorer import _form
    from ._stdlib import describe, inventory

    modules = {entry["name"] for entry in inventory()}
    module = target
    while module and module not in modules:
        module = module.rpartition(".")[0]
    if not module:
        return _external(target)
    data = describe(module)
    name = target[len(module) + 1 :]
    symbols = {s["name"]: s for s in data["symbols"]}
    symbol = symbols.get(name)
    if not symbol:
        raise ValueError(
            data["reason"] or "Select a listed symbol, for example math.sqrt."
        )
    form = _form(module, symbol, symbols)
    return {
        "target": target,
        "inputs": form["parameters"],
        "implementation": data["kind"],
        "source": symbol["source"],
        "signature": symbol["signature"],
        "declarations": symbol["overloads"],
        "diagnostics": data["diagnostics"]
        + ([form["reason"]] if form["reason"] else []),
    }


def review(target, against):
    if target == "." or target.endswith(".py"):
        if against:
            raise ValueError("Select one local function to compare with a baseline.")
        data = _read("list") if target == "." else _read("inspect", target)
        items = [_local(item) for item in data["functions"] if item["public"]]
    elif "." in target and ":" not in target:
        if against:
            raise ValueError("Choose a local function for a source comparison.")
        items = [_library(target)]
    else:
        items = [_local(_read("inspect", target, "--examples"))]
    report = {"version": 1, "scope": _SCOPE, "items": items}
    if against:
        report["comparison"] = _read("inspect", target, "--against", against)
    return report


def _show(report):
    print(report["scope"])
    for item in report["items"]:
        location = f" (line {item['line']})" if "line" in item else ""
        print(f"\n{item['target']}{item['signature']}{location}")
        if "implementation" in item:
            print("  Implementation", item["implementation"])
        print("  Type evidence", item["source"])
        for signature in item["declarations"]:
            print("   ", signature)
        for parameter in item.get("inputs", []):
            print(f"  Suggested input {parameter['name']} · {parameter['control']}")
        for note in item["diagnostics"]:
            print("  Review", note)
        for field in item.get("fields", []):
            name = field["name"]
            required = "required" if field["required"] else "optional"
            example = " · no explicit example" if field["example"] is False else ""
            print(
                f"  {name} · CLI {field['cli']} · TUI/desktop/web "
                f"{field['control'] or 'unresolved'} · HTTP/MCP {required}{example}"
            )
    if "comparison" in report:
        changes = report["comparison"]["changes"]
        print(f"\n{len(changes)} source changes or unresolved comparisons")
        for change in changes:
            print(" ", change.get("field", ""), change["kind"], change["message"])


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
