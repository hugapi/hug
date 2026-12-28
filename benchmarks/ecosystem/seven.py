"""Exercise public, local examples through seven adapters, without rendering GUIs."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ADAPTERS = ["python", "cli", "tui", "flutter", "flutter_web", "http", "mcp"]

# Each row fixes the source, optional stub, public inputs, expected result and
# a single deliberate source edit. Only JSON results cross adapter boundaries.
CASES = {
    "local": (
        "def probe(value: int) -> int:\n    return value + 1\n",
        None,
        {"value": 4},
        5,
        "+ 1",
        "+ 2",
    ),
    "adapted": (
        """import idna

def probe(value: str) -> str:
    return idna.encode(value).decode("ascii")
""",
        None,
        {"value": "bücher.example"},
        "xn--bcher-kva.example",
        "return idna",
        'return "bad" + idna',
    ),
    "stub": (
        "def probe(value):\n    return value * 2\n",
        "def probe(value: int) -> int: ...\n",
        {"value": 6},
        12,
        "* 2",
        "* 3",
    ),
    "objects": (
        """from PIL import Image

def probe(colors: list[str]):
    image = Image.new("RGB", (8, 4), colors[0])
    small = image.resize((2, 2))
    gray = small.convert("L")
    return {"size": list(gray.size), "pixels": list(gray.tobytes())}
""",
        None,
        {"colors": ["blue", "red"]},
        {"size": [2, 2], "pixels": [29] * 4},
        "colors[0]",
        "colors[1]",
    ),
}


def check(directory, *flags):
    process = subprocess.run(
        [
            str(Path(sys.executable).with_name("hug")),
            "test",
            "file.py:probe",
            "--interfaces",
            *flags,
            "--json",
        ],
        env={**os.environ, "HUG_PYTHON": sys.executable},
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    return {
        "code": process.returncode,
        "report": json.loads(process.stdout) if process.stdout else {},
        "stderr": process.stderr,
    }


def probe(case):
    source, stub, inputs, expected, old, new = case
    with tempfile.TemporaryDirectory() as directory:
        script = Path(directory, "file.py")
        script.write_text(source)
        if stub:
            script.with_suffix(".pyi").write_text(stub)
        fixture = {
            "name": "Reviewed",
            "inputs": inputs,
            "expect": expected,
            "adapters": ADAPTERS,
        }
        script.with_suffix(".probe.hug.json").write_text(
            json.dumps({"version": 1, "cases": [fixture]})
        )
        results = {"plan": check(directory, "--plan")}
        for stage, content in [
            ("before", source),
            ("broken", source.replace(old, new)),
            ("restored", source),
        ]:
            script.write_text(content)
            results[stage] = check(directory)
        return results


def verified(results):
    plan = results["plan"]["report"]
    if (
        results["plan"]["code"] != 0
        or plan.get("executed") is not False
        or plan.get("runtime_checked") is not False
        or not plan.get("revision")
        or len(plan.get("cases", [])) != 1
        or set(plan["cases"][0]["adapters"]) != set(ADAPTERS)
    ):
        return False
    for stage in ["before", "broken", "restored"]:
        broken = stage == "broken"
        result = results[stage]
        report = result["report"]
        rows = [row for row in report.get("checks", []) if row["adapter"] in ADAPTERS]
        if (
            result["code"] != int(broken)
            or len(rows) != len(ADAPTERS)
            or {row["adapter"] for row in rows} != set(ADAPTERS)
            or any(row["status"] != ("failed" if broken else "passed") for row in rows)
            or (report.get("revision") == plan["revision"]) == broken
        ):
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    failures = []
    for name, case in CASES.items():
        results = probe(case)
        (args.output / f"{name}.json").write_text(json.dumps(results, indent=2))
        if not verified(results):
            failures.append(name)
        print(
            name,
            [r["report"].get("status", "plan") for r in results.values()],
            flush=True,
        )
    if failures:
        sys.exit("Check reports for " + ", ".join(failures))


if __name__ == "__main__":
    main()
