"""Time a fresh installed process, including the Python worker when required."""

import argparse
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_runtime import FIXTURE, HUG, request, server


def elapsed(start):
    return (perf_counter_ns() - start) / 1e6


def command(root, *args):
    start = perf_counter_ns()
    result = subprocess.run(
        [HUG, *args],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=15,
        env=dict(os.environ, HUG_PYTHON=sys.executable),
        check=True,
    )
    return elapsed(start), result.stdout


def sample(root, tree):
    duration, help_text = command(root, "--help")
    if "hug" not in help_text:
        raise ValueError(help_text)
    inspect_time, inspection = command(tree, "inspect", "calculate_shipping", "--json")
    if json.loads(inspection)["target"] != "file.py:calculate_shipping":
        raise ValueError(inspection)
    run, output = command(root, "run", "calculate_shipping", "10")
    if output != "12.5\n":
        raise ValueError(output)

    start = perf_counter_ns()
    with server(root, "calculate_shipping") as host:
        status, cookie, html = request(host)
        get = elapsed(start)
        if status != 200 or 'name="weight"' not in html:
            raise ValueError("Missing form")
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        status, _, html = request(
            host,
            {"_hug_csrf": token, "weight": "10", "international": "true"},
            Cookie=cookie.split(";")[0],
        )
        post = elapsed(start)
        if status != 200 or '<pre id="hug-result">45.0</pre>' not in html:
            raise ValueError("Incorrect quote")
    return {
        "help": duration,
        "inspect": inspect_time,
        "run": run,
        "first_get": get,
        "first_result": post,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--files", type=int, default=100)
    args = parser.parse_args()
    if min(args.samples, args.files) < 1:
        parser.error("Use at least one sample and file")
    with (
        tempfile.TemporaryDirectory() as folder,
        tempfile.TemporaryDirectory() as project,
    ):
        root, tree = Path(folder), Path(project)
        shutil.copy(FIXTURE, root)
        (tree / "file.py").write_text(FIXTURE.read_text() + "\n" * 97)
        for i in range(1, args.files):
            (tree / f"module{i}.py").write_text(
                "".join(f"def f_{i}_{j}(): return {j}\n" for j in range(100))
            )
        samples = [sample(root, tree) for _ in range(args.samples)]
    p95 = {
        key: sorted(s[key] for s in samples)[math.ceil(0.95 * len(samples)) - 1]
        for key in samples[0]
    }
    print(
        json.dumps(
            {
                "system": platform.platform(),
                "python": platform.python_version(),
                "hug": command(Path.cwd(), "--version")[1].strip(),
                "files": args.files,
                "p95_ms": p95,
                "samples_ms": samples,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
