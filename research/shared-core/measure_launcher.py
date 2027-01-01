"""Time a launcher that answers help and mistakes without starting Python.

python measure_launcher.py LAUNCHER OUTPUT_OF_ISORT_CASE

LAUNCHER is built from launcher/. Valid words make it start the Python
launcher, so a real run shows what it adds.
"""

import ast
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CASES = {
    "help": (["--help"], 0),
    "version": (["--version"], 0),
    "bad option": (["--nope"], 2),
    "sort stdin": (["-"], 0),
}


def plan(module):
    """The saved plan, read without importing the generated module."""
    for node in ast.parse(module.read_text()).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "PLAN":
            return ast.literal_eval(node.value)
    raise SystemExit(f"{module} has no plan")


def main():
    launcher, root = (Path(word).resolve() for word in sys.argv[1:])
    script = root / "pure/env/bin/isort"
    with tempfile.TemporaryDirectory() as folder:
        saved = Path(folder, "plan.json")
        saved.write_bytes(plan(root / "native/launch_isort.py"))
        commands = {
            "starts Python": [script],
            "Rust first": [launcher, saved, root / "pure/env/bin/python", script],
        }
        times = {(case, name): [] for case in CASES for name in commands}
        for _ in range(42):
            for case, (words, status) in CASES.items():
                answers = []
                for name, command in commands.items():
                    start = time.perf_counter()
                    result = subprocess.run(
                        [*command, *words],
                        input=b"import sys\nimport os\n",
                        capture_output=True,
                        check=False,
                    )
                    times[case, name].append((time.perf_counter() - start) * 1000)
                    answers.append((result.returncode, result.stdout))
                if answers[0] != answers[1] or answers[0][0] != status:
                    raise SystemExit(f"{case}: {answers}")
    for (case, name), found in times.items():
        print(f"{case:12}{name:16}{statistics.median(found[2:]):7.1f} ms")


if __name__ == "__main__":
    main()
