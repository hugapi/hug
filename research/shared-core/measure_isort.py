"""Time isort's installed scripts, and a tiny command, from start to exit.

python measure_isort.py OUTPUT_OF_ISORT_CASE [--samples 40] [--json FILE]

Every sample is a fresh process. Variants take turns, so drift hits them all.
"""

import argparse
import json
import os
import platform
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

VARIANTS = ("today", "native", "pure", "split")
SOURCE = b"import sys\nimport os\n"
CASES = {
    "help": (["--help"], 0),
    "version": (["--version"], 0),
    "bad option": (["--nope"], 2),
    "bad value": (["-l", "wide", "a.py"], 2),
    "sort stdin": (["-"], 0),
    "check a file": (["--check-only", "sorted.py"], 0),
}

# The smallest useful command, to show what Hug itself costs a real run.
GREET = """
def greet(*, name: str = "you") -> None:
    print("Hello", name)
"""
TODAY = """
import sys
from greet import greet
from hug_cli import Command
greeting = Command(greet)
if __name__ == "__main__":
    sys.exit(greeting.main())
"""


def tiny(root, folder):
    """Commands that run greet today, and through a saved plan."""
    Path(folder, "greet.py").write_text(GREET)
    Path(folder, "today.py").write_text(TODAY)
    Path(folder, "live.py").write_text(TODAY.replace("hug_cli", "hug"))
    python = root / "native/env/bin/python"
    tool = Path(__file__).resolve().with_name("saved_plan.py")
    for output in (["native.py"], ["pure.py", "--pure"]):
        subprocess.run(
            [python, tool, "live:greeting", *output],
            check=True,
            cwd=folder,
            env={**os.environ, "PYTHONPATH": folder},
        )
    return {
        "today": [root / "today/env/bin/python", "today.py", "--name", "Ada"],
        "native": [python, "native.py", "--name", "Ada"],
        "pure": [python, "pure.py", "--name", "Ada"],
        "live": [python, "live.py", "--name", "Ada"],
    }


def timed(command, status, folder):
    start = time.perf_counter()
    result = subprocess.run(
        command, check=False, input=SOURCE, capture_output=True, cwd=folder
    )
    elapsed = (time.perf_counter() - start) * 1000
    if result.returncode != status:
        raise SystemExit(f"{command}: {result.returncode}\n{result.stderr.decode()}")
    return elapsed, result.stdout, result.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--samples", type=int, default=40)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    root = args.folder.resolve()
    rows = {("python", "starts and exits"): []}
    rows |= {(name, "run greet"): [] for name in ("today", "native", "pure", "live")}
    rows |= {(v, case): [] for case in CASES for v in VARIANTS}
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "sorted.py").write_text("import os\nimport sys\n")
        python = root / "native/env/bin/python"
        greet = tiny(root, folder)
        for sample in range(args.samples + 2):
            answers = {}
            for (variant, case), times in rows.items():
                if variant == "python":
                    command, status = [python, "-c", "pass"], 0
                elif case == "run greet":
                    command, status = greet[variant], 0
                else:
                    words, status = CASES[case]
                    command = [root / variant / "env/bin/isort", *words]
                elapsed, *answer = timed(command, status, folder)
                # Each variant has to give the same answer, not only a fast one.
                if variant != "python" and answers.setdefault(case, answer) != answer:
                    raise SystemExit(f"{variant}: {case} gave another answer")
                if sample >= 2:
                    times.append(elapsed)
    print(f"{platform.system()} {platform.machine()}, {args.samples} samples, ms")
    print(f"load {os.getloadavg()[0]:.1f}, {os.cpu_count()} processors")
    found = []
    for (variant, case), times in rows.items():
        times.sort()
        median, late = statistics.median(times), times[int(len(times) * 0.95)]
        found.append([variant, case, round(median, 2), round(late, 2)])
        print(f"{case:18}{variant:8}{median:8.1f} median{late:8.1f} p95")
    if args.json:
        args.json.write_text(json.dumps(found, indent=1) + "\n")


if __name__ == "__main__":
    main()
