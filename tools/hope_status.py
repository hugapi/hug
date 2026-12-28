"""Report offline HOPE evidence. Only --verify runs trusted checkout tests."""

import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tools/hope"
SUITES = ("checkout", "installed", "browser", "rust", "flutter")
PASS = "Verified"
BAD = {"Failed", "Missing test", "Contradictory evidence", "Invalid reference"}
UNAVAILABLE = "Environment unavailable"
STALE = "Stale evidence"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def encode(data):
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local(name):
    path = ROOT / name
    if not path.resolve().is_relative_to(ROOT) or not path.is_file():
        raise ValueError(f"Invalid file {name}")
    return path


def references(row):
    for check in row["tests"]:
        name, selector = check.split("::", 1)
        suite = row["suite"]
        body = local(name).read_text(encoding="utf8")
        if suite == "rust":
            ok = (
                re.fullmatch(r"crates/[\w-]+/tests/\w+\.rs", name)
                and re.fullmatch(r"\w+", selector)
                and re.search(rf"^fn {selector}\(", body, re.MULTILINE)
            )
        elif suite == "flutter":
            ok = re.fullmatch(r"flutter/test/\w+\.dart", name) and re.search(
                r"""test(?:Widgets)?\(\s*['"]""" + re.escape(selector) + """['"]""",
                body,
            )
        else:
            cls, method = selector.split(".")
            directory = "browser_tests" if suite == "browser" else "tests"
            ok = (
                re.fullmatch(directory + r"/test_\w+\.py", name)
                and method.startswith("test_")
                and any(
                    isinstance(c, ast.ClassDef)
                    and c.name == cls
                    and any(
                        isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and m.name == method
                        for m in c.body
                    )
                    for c in ast.parse(body).body
                )
            )
        if not ok:
            raise ValueError(check)


def fingerprint(row, proposal):
    sources = row["source"] + [test.split("::")[0] for test in row["tests"]]
    return {
        "requirement": digest(encode(row).encode()),
        "proposal": proposal["sha256"],
        "revision": proposal["revision"],
        "files": {name: digest(local(name).read_bytes()) for name in sources},
    }


def installed(row):
    dist = importlib.metadata.distribution("hug")
    files = {}
    for f in dist.files or []:
        path = Path(dist.locate_file(f))
        if (
            str(f).startswith("hug/")
            and path.suffix in (".py", ".so", ".pyd", ".pyi")
            or path.name in ("hug", "hug.exe")
            and path.is_file()
        ):
            files[str(f)] = digest(path.read_bytes())
    for name in row["source"]:
        if name.startswith("python/hug/") and files.get(name[7:]) != digest(
            local(name).read_bytes()
        ):
            raise OSError(f"Installed source differs from {name}")
    if not any("hug/_native." in f for f in files):
        raise OSError("Missing Hug native extension")
    binary = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
    if not binary.is_file() or digest(binary.read_bytes()) not in files.values():
        raise OSError("Use the interpreter beside the installed Hug executable")
    if row["suite"] == "browser":
        importlib.metadata.distribution("playwright")
    return {
        "hug": dist.version,
        "installed_sha256": digest(encode(files).encode()),
        "cli_sha256": digest(binary.read_bytes()),
    }


def run_test(suite, test):
    name, selector = test.split("::", 1)
    path = local(name)
    cwd = ROOT
    env = dict(
        os.environ,
        HUG_PYTHON=sys.executable,
        HUG_BIN=str(
            Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
        ),
    )
    if suite == "rust":
        command = [
            "cargo",
            "test",
            "--offline",
            "--locked",
            "-p",
            name.split("/")[1],
            "--test",
            path.stem,
            "--",
            selector,
            "--exact",
        ]
    elif suite == "flutter":
        cwd = ROOT / "flutter"
        command = [
            "flutter",
            "test",
            "--no-pub",
            "--machine",
            f"test/{path.name}",
            "--name",
            "^" + re.escape(selector) + "$",
        ]
    else:
        # -I excludes the checkout and user site. Add just the reviewed tests.
        command = [
            sys.executable,
            "-IB",
            "-c",
            "import sys,unittest; sys.path.insert(0,sys.argv.pop(1)); unittest.main(module=None,verbosity=2)",
            str(path.parent),
            f"{path.stem}.{selector}",
        ]
    if (
        not shutil.which(command[0])
        or suite == "flutter"
        and not (cwd / ".dart_tool/package_config.json").exists()
    ):
        return {
            "test": test,
            "state": UNAVAILABLE,
            "reason": f"Prepare {suite} toolchain and dependencies",
        }
    try:
        proc = subprocess.run(
            command,
            check=False,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=240,
        )
    except subprocess.TimeoutExpired:
        return {"test": test, "state": "Failed", "reason": "240 second timeout"}
    output = proc.stdout.decode(errors="replace")
    state = "Failed"
    if not proc.returncode:
        state = "Missing test"
        if suite == "rust":
            if (
                f"test {selector} ... ok" in output
                and "test result: ok. 1 passed" in output
            ):
                state = PASS
            elif "1 ignored" in output:
                state = "Skipped"
        elif suite == "flutter":
            events = [
                json.loads(line) for line in output.splitlines() if line.startswith("{")
            ]
            ids = {
                e["test"]["id"]
                for e in events
                if e.get("type") == "testStart" and e["test"]["name"] == selector
            }
            ends = [
                e for e in events if e.get("type") == "testDone" and e["testID"] in ids
            ]
            if len(ends) == 1 and ends[0]["result"] == "success":
                state = "Skipped" if ends[0]["skipped"] else PASS
        elif re.search(r"^Ran 1 test in ", output, re.MULTILINE):
            if "skipped=" in output or "expected failures=" in output:
                state = "Skipped"
            elif re.search(
                rf"^{re.escape(selector.split('.')[-1])} \({re.escape(path.stem + '.' + selector)}\).*ok$",
                output,
                re.MULTILINE,
            ) and output.rstrip().endswith("OK"):
                state = PASS
    if state != PASS:
        print(test, state, output[-1200:], file=sys.stderr)
    return {
        "test": test,
        "state": state,
        "command": command,
        "exit": proc.returncode,
        "output_sha256": digest(proc.stdout),
    }


def outcome(results):
    states = {r["state"] for r in results}
    for state in ("Failed", "Missing test", UNAVAILABLE, "Skipped"):
        if state in states:
            return state
    return PASS if states == {PASS} else "Contradictory evidence"


def verify(row, inputs):
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    artifact = {}
    try:
        if row["suite"] in ("installed", "browser"):
            artifact = installed(row)
        results = [run_test(row["suite"], test) for test in row["tests"]]
    except (OSError, importlib.metadata.PackageNotFoundError) as exc:
        results = [
            {"test": test, "state": UNAVAILABLE, "reason": str(exc)}
            for test in row["tests"]
        ]
    return {
        "inputs": inputs,
        "revision": revision,
        "artifact": artifact,
        "platform": platform.platform(),
        "python": sys.version,
        "observed": datetime.now(UTC).isoformat(),
        "results": results,
        "state": outcome(results),
    }


def evaluate(row, proposal, args):
    path = args.evidence / (row["id"] + ".json")
    receipt = read(path) if path.exists() else None
    if row["section"] not in proposal["sections"]:
        return "Invalid reference", receipt, "Unknown proposal section"
    try:
        references(row)
    except (ValueError, SyntaxError) as exc:
        return "Missing test", receipt, str(exc)
    try:
        inputs = fingerprint(row, proposal)
    except ValueError as exc:
        return "Invalid reference", receipt, str(exc)
    if args.proposals:
        file = args.proposals / proposal["path"]
        if not file.is_file() or digest(file.read_bytes()) != proposal["sha256"]:
            return STALE, receipt, "Review changed or missing proposal before repinning"
    if not row["tests"]:
        return row["state"], None, row["gap"]
    if args.verify:
        receipt = verify(row, inputs)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=path.parent, delete=False, encoding="utf8"
        ) as tmp:
            tmp.write(encode(receipt) + "\n")
        os.replace(tmp.name, path)
        inputs = fingerprint(row, proposal)
    if receipt is None:
        return "Missing evidence", None, "Run the mapped checks"
    if receipt["inputs"] != inputs:
        return STALE, receipt, "Proposal, mapping, implementation or test changed"
    results = receipt["results"]
    if (
        [r["test"] for r in results] != row["tests"]
        or outcome(results) != receipt["state"]
        or any(
            r["state"] == PASS and (r.get("exit") != 0 or not r.get("output_sha256"))
            for r in results
        )
    ):
        return "Contradictory evidence", receipt, "Inconsistent test outcomes"
    return receipt["state"], receipt, ""


def dashboard(report):
    def links(row):
        return " ".join(
            f'<a href="{escape((ROOT / n.split("::")[0]).as_uri())}">{escape(n)}</a>'
            for n in row["source"] + row["tests"]
        )

    rows = []
    for row in report["requirements"]:
        receipt = row["receipt"] or {}
        proof = " ".join(
            str(receipt.get(key, "")) for key in ("observed", "revision", "platform")
        )
        fields = [
            row["hope"],
            row["id"],
            row["description"],
            row["state"],
            row["area"],
            row["change"],
            row["gap"],
            row["reason"],
            proof,
        ]
        rows.append(
            "<tr>"
            + "".join(f"<td>{escape(v)}</td>" for v in fields)
            + f"<td>{links(row)}</td></tr>"
        )
    return (
        """<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Hug • HOPE evidence</title>
<style>body{font:16px/1.5 system-ui;color:#172839;margin:2rem}th,td{padding:.6rem;text-align:left;vertical-align:top;border-bottom:1px solid #ddd;overflow-wrap:anywhere;min-width:7rem}table{border-collapse:collapse;width:100%}th{background:#123b45;color:white;position:sticky;top:0}a{color:#006569}input,select{padding:.5rem;font:inherit}td:nth-child(3),td:last-child{min-width:17rem}</style>
<h1>HOPE evidence</h1><p>Selected checks only. Mapping is partial. A green check covers the stated behavior in the recorded environment.</p>
<label>Search <input id=q type=search></label> <label>State <select id=s><option value="">All</option></select></label> <label>Area <select id=a><option value="">All</option></select></label>
<table><thead><tr><th>HOPE<th>Requirement<th>Behavior<th>State<th>Area<th>Baseline<th>Remaining work<th>Reason<th>Receipt<th>References</thead><tbody>"""
        + "".join(rows)
        + """</tbody></table>
<script>const rows=[...document.querySelectorAll('tbody tr')], q=document.querySelector('#q'),s=document.querySelector('#s'),a=document.querySelector('#a');
for(const [select,i] of [[s,3],[a,4]]) for(const value of [...new Set(rows.map(r=>r.cells[i].textContent))].sort())select.add(new Option(value,value));
document.oninput=()=>{for(const r of rows)r.hidden=!r.textContent.toLowerCase().includes(q.value.toLowerCase())||s.value&&s.value!==r.cells[3].textContent||a.value&&a.value!==r.cells[4].textContent}</script></html>"""
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hope", action="append")
    p.add_argument("--suite", choices=SUITES, action="append")
    p.add_argument(
        "--verify",
        action="store_true",
        help="Run selected tests in this trusted checkout",
    )
    p.add_argument("--all", action="store_true", help="Show all proposals (default)")
    p.add_argument("--changed", action="store_true")
    p.add_argument("--unverified", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--html", type=Path, nargs="?", const=ROOT / "target/hope/index.html"
    )
    p.add_argument(
        "--proposals",
        type=Path,
        help="Compare selected canonical files with a local HOPE checkout",
    )
    p.add_argument("--baseline", type=Path, help="Previous JSON report")
    p.add_argument("--evidence", type=Path, default=ROOT / "target/hope/receipts")
    args = p.parse_args()
    inventory = read(DATA / "inventory.json")
    mappings = read(DATA / "requirements.json")
    if args.hope and set(args.hope) - inventory.keys():
        p.error("Unknown proposal")
    previous = (
        {r["id"]: r for r in read(args.baseline)["requirements"]}
        if args.baseline
        else {}
    )
    rows = []
    seen = set()
    for row in mappings:
        key = row["id"]
        if (
            key in seen
            or not re.fullmatch(r"[a-z0-9-]+", key)
            or row["hope"] not in inventory
            or (row["tests"] and row["suite"] not in SUITES)
            or (
                not row["tests"]
                and row["state"]
                not in {
                    "Partial",
                    "Implemented but unverified",
                    "Missing implementation",
                    "Manual verification required",
                    "Informational",
                    "Deferred",
                    "Draft",
                }
            )
        ):
            p.error(f"Invalid mapping {key}")
        seen.add(key)
        if (
            args.hope
            and row["hope"] not in args.hope
            or args.suite
            and row["suite"] not in args.suite
        ):
            continue
        proposal = inventory[row["hope"]]
        state, receipt, reason = evaluate(row, proposal, args)
        old = previous.get(key, {}).get("state")
        change = (
            ""
            if not args.baseline
            else (
                "New"
                if not old
                else "Unchanged"
                if old == state
                else "Regression"
                if old == PASS
                else f"Was {old}"
            )
        )
        if (
            args.changed
            and state != STALE
            and change in ("", "Unchanged")
            or args.unverified
            and state == PASS
        ):
            continue
        rows.append(
            row
            | {"state": state, "receipt": receipt, "reason": reason, "change": change}
        )
    report = {
        "proposals": inventory,
        "requirements": rows,
        "unmapped": sorted(inventory.keys() - {row["hope"] for row in mappings}),
        "summary": dict(Counter(r["state"] for r in rows)),
    }
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(dashboard(report), encoding="utf8")
    if args.json:
        print(encode(report))
    else:
        for r in rows:
            print(r["id"], r["state"], r["change"], r["description"], r["reason"])
        print(
            len(inventory),
            "proposals including drafts. Unmapped:",
            ", ".join(report["unmapped"]),
        )
        print(report["summary"])
    return int(
        any(
            r["state"] in BAD
            or r["change"] == "Regression"
            or args.verify
            and r["tests"]
            and r["state"] != PASS
            for r in rows
        )
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
        subprocess.CalledProcessError,
    ) as exc:
        sys.exit(f"HOPE data error: {exc}")
