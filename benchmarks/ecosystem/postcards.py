"""Run the installed seven-adapter postcard regression drill in disposable copies."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

SHOP = Path(__file__).resolve().parents[2] / "examples/postcards"
HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
EVIDENCE = {
    "python": "direct_call",
    "cli": "cli_process",
    "http": "in_memory_http",
    "tui": "terminal_session",
    "flutter": "flutter_session",
    "flutter_web": "flutter_web_loopback",
    "mcp": "mcp_stdio",
}
# Each edit still computes a valid result of the same shape. Keep the
# independently authored expectations intact, including the adjacent stub.
EDITS = {
    "cards.py:sheets": ("copies + 11", "copies + 10"),
    "cards.py:address": ('decode("ascii")', 'decode("ascii").upper()'),
    "file.py:quote": ("4.50", "5.00"),
    "cards.py:postmark": ("stamp.isoformat()", "stamp.strftime('%d-%m-%Y')"),
    "cards.py:proof": ("FLIP_LEFT_RIGHT", "FLIP_TOP_BOTTOM"),
}


def check(folder, target, *options):
    result = subprocess.run(
        [HUG, "test", target, "--interfaces", *options, "--json"],
        cwd=folder,
        env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_STUB_PATH=""),
        capture_output=True,
        encoding="utf-8",
        timeout=90,
        check=False,
    )
    if not result.stdout:
        # Invalid fixture plans can emit only a diagnostic, even with --json.
        return {"code": result.returncode, "report": {}, "diagnostic": result.stderr}
    return {"code": result.returncode, "report": json.loads(result.stdout)}


def exercise(target):
    filename, _ = target.split(":")
    old, new = EDITS[target]
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        for item in SHOP.iterdir():
            if item.suffix in {".py", ".pyi", ".json"}:
                shutil.copyfile(item, folder / item.name)
        script = folder / filename
        original = script.read_bytes()
        if original.count(old.encode()) != 1:
            raise ValueError(f"Review the deliberate edit for {target}")
        results = {
            "plan": check(folder, target, "--plan"),
            "before": check(folder, target),
        }
        script.write_bytes(original.replace(old.encode(), new.encode()))
        results["broken"] = check(folder, target)
        script.write_bytes(original)
        results["restored"] = check(folder, target)
        results["examples_plan"] = check(folder, target, "--examples", "all", "--plan")
        results["examples"] = check(folder, target, "--examples", "all")
        return results


def planned(result, source):
    report = result["report"]
    cases = report.get("cases", [])
    return (
        result["code"] == 0
        and report.get("executed") is False
        and report.get("runtime_checked") is False
        and report.get("revision")
        and report.get("evidence") == EVIDENCE
        and len(cases) == 1
        and cases[0]["source"] == source
        and cases[0]["expectation"] == "returns"
        and sorted(cases[0]["adapters"]) == sorted(EVIDENCE)
    )


def matches(result, revision, *, broken=False):
    report = result["report"]
    status = "failed" if broken else "passed"
    if (
        result["code"] != int(broken)
        or report.get("status") != status
        or not report.get("revision")
        or (report["revision"] == revision) == broken
    ):
        return False
    rows = [r for r in report["checks"] if r["status"] != "skipped"]
    if sorted(row["adapter"] for row in rows) != sorted(EVIDENCE):
        return False
    for row in rows:
        adapter = row["adapter"]
        if (
            row["case"] != 1
            or row["status"] != status
            or row["evidence"] != EVIDENCE[adapter]
        ):
            return False
        # A failed MCP startup, timeout or transport error cannot prove
        # that the changed value reached the client.
        if broken and adapter == "mcp":
            if row.get("reason") != "MCP result differed from the example":
                return False
        elif row.get("reason"):
            return False
    return True


def verified(target, results):
    if not planned(results["plan"], "example"):
        return False
    revision = results["plan"]["report"]["revision"]
    for stage in ("before", "broken", "restored"):
        if not matches(results[stage], revision, broken=stage == "broken"):
            return False
    plan, run = results["examples_plan"], results["examples"]
    if target == "cards.py:proof":
        # Inline fixture cases are outside the scalar assertion catalog.
        return all(
            result["code"] == 2
            and result["report"].get("status") == "not_executed"
            and result["report"].get("checks") == []
            for result in (plan, run)
        )
    return planned(plan, "decorator") and matches(run, plan["report"]["revision"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    failures = []
    for target in EDITS:
        results = exercise(target)
        passed = verified(target, results)
        path = args.output / (target.split(":")[1] + ".json")
        path.write_text(
            json.dumps(
                {"target": target, "verified": passed, "results": results}, indent=2
            )
            + "\n",
            encoding="utf-8",
        )
        print(target, "verified" if passed else "check report", flush=True)
        if not passed:
            failures.append(target)
    if failures:
        sys.exit("Check reports for " + ", ".join(failures))


if __name__ == "__main__":
    main()
