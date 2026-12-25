"""Schedule shipping JSON at successive offered rates against one local Hug worker."""

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

HERE = Path(__file__).resolve().parent
WARM = runpy.run_path(str(HERE / "warm_release.py"))
COMMON = WARM["COMMON"]


def score(phase):
    """Keep the number of late successes and separate client delay from elapsed time."""
    samples = phase.pop("samples")
    phase["late"] = {
        "scheduled": sum(
            1 for r in samples if r and r[2] == "ok" and r[0] + r[1] > 2_000_000
        ),
        "dispatch": sum(1 for r in samples if r and r[2] == "ok" and r[0] > 2_000_000),
        "elapsed": sum(1 for r in samples if r and r[2] == "ok" and r[1] > 2_000_000),
    }
    return samples


async def main(args):
    for key in list(os.environ):
        if key.startswith("HUG_") or key in {"PYTHONHOME", "PYTHONPATH"}:
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    env = COMMON["environment"]()
    del env["commands"], env["expected_stdout"]
    env["drivers"] = {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        for name in (
            "capacity.py",
            "warm_release.py",
            "form.py",
            "http.py",
            "compare.py",
        )
    }
    report = {
        "environment": env,
        "options": {k: v for k, v in vars(args).items() if k != "output"},
        "runs": [],
    }
    args.output.mkdir()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copy(COMMON["FIXTURE"], root)
        for rate in args.rates:
            options = argparse.Namespace(**report["options"], rate=rate)
            run = await WARM["run"]("json", root, options)
            samples = {name: score(run[name]) for name in ("warm", "fixed")}
            raw = json.dumps(samples, separators=(",", ":")).encode()
            (args.output / f"{rate}.json.gz").write_bytes(
                gzip.compress(raw, compresslevel=3, mtime=0)
            )
            run["samples_sha256"] = hashlib.sha256(raw).hexdigest()
            run["rate"] = rate
            report["runs"].append(run)
            (args.output / "summary.json").write_text(
                json.dumps(report, indent=2) + "\n"
            )
            fixed = run["fixed"]
            print(
                rate,
                fixed["outcomes"],
                fixed["total"],
                fixed["dispatch_delay"],
                flush=True,
            )
            if run["recovery"] != "ok" or any(
                run[name]["outcomes"] != {"ok": rate * seconds}
                for name, seconds in (("warm", args.warmup), ("fixed", args.seconds))
            ):
                return 1
            if fixed["total"]["p99_ms"] > 2:
                break
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rates", nargs="+", type=int, required=True)
    parser.add_argument("--worker-cpus", nargs="+", type=int, required=True)
    parser.add_argument("--connections", type=int, default=16)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if (
        min(args.connections, args.warmup, args.seconds, *args.rates) < 1
        or args.rates != sorted(set(args.rates))
        or args.rates[0] * args.seconds < 100
        or set(args.worker_cpus) & os.sched_getaffinity(0)
    ):
        parser.error(
            "Use positive counts, increasing rates with at least 100 tickets, and separate CPU sets."
        )
    sys.exit(asyncio.run(main(args)))
