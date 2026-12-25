"""Linux idle cost of hug dev's local import watcher, measured via procfs."""

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import sysconfig
import tempfile
import time
from pathlib import Path

HUG = Path(sysconfig.get_path("scripts")) / "hug"
CASES = [(0, 0), (40, 8000), (400, 8000), (400, 39000), (400, 43000)]


def counters(pid):
    proc = Path("/proc") / str(pid)
    # Strip pid and the parenthesized process name. utime and stime are
    # fields 14 and 15, measured in clock ticks of supervisor CPU time.
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    cpu = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    io = dict(line.split(": ") for line in (proc / "io").read_text().splitlines())
    return cpu, int(io["rchar"]), int(io["syscr"])


def sample(root, count, padding, seconds):
    imports = "".join(f"import dep{i}\n" for i in range(count))
    (root / "demo.py").write_text(
        "import hug\n" + imports + '@hug.get("/x")\ndef x(): return 1\n'
    )
    for i in range(count):
        (root / f"dep{i}.py").write_text("#" + "a" * padding + "\n")

    rejected = count * padding > 16 * 1024 * 1024
    out, err = root / "out", root / "err"
    with out.open("wb") as stdout, err.open("wb") as stderr:
        child = subprocess.Popen(
            [HUG, "dev", "demo.py"],
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            stdout=stdout,
            stderr=stderr,
        )
        try:
            deadline = time.monotonic() + 15
            while child.poll() is None and time.monotonic() < deadline:
                if out.read_bytes().startswith(b"http://127.0.0.1:"):
                    if rejected:
                        raise RuntimeError("Over-limit graph unexpectedly served")
                    break
                if rejected and b"16 MiB" in err.read_bytes():
                    break
                time.sleep(0.02)
            else:
                raise RuntimeError(f"Unexpected startup: {err.read_text()}")
            time.sleep(0.4)
            initial = out.stat().st_size, err.stat().st_size
            start = time.monotonic()
            cpu, read, calls = counters(child.pid)
            time.sleep(seconds)
            cpu_end, read_end, calls_end = counters(child.pid)
            elapsed = time.monotonic() - start
            if child.poll() is not None or initial != (
                out.stat().st_size,
                err.stat().st_size,
            ):
                raise RuntimeError(f"Supervisor did not stay idle: {err.read_text()}")
            return {
                "imports": count,
                "padding": padding,
                "over_limit": rejected,
                "seconds": round(elapsed, 3),
                "cpu_percent_one_core": round(100 * (cpu_end - cpu) / elapsed, 2),
                "logical_mib_per_second": round((read_end - read) / elapsed / 2**20, 2),
                "read_calls_per_second": round((calls_end - calls) / elapsed),
            }
        finally:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=5.0, help="per graph")
    args = parser.parse_args()
    if not sys.platform.startswith("linux") or not HUG.is_file():
        parser.error("Use Linux with Hug installed in the current Python environment.")
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("Provide a positive finite duration.")
    results = []
    for count, size in CASES:
        with tempfile.TemporaryDirectory() as directory:
            results.append(sample(Path(directory), count, size, args.seconds))
    print(
        json.dumps(
            {
                "system": platform.platform(),
                "python": platform.python_version(),
                "hug_sha256": hashlib.sha256(HUG.read_bytes()).hexdigest(),
                "cases": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
