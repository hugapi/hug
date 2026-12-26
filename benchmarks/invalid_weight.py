"""Check bounded shipping load and independently count entries into Python."""

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

HERE = Path(__file__).resolve().parent
WARM = runpy.run_path(str(HERE / "warm_release.py"))
HTTP = WARM["HTTP"]
COMMON = WARM["COMMON"]
ERROR = {
    "errors": [
        {
            "code": "invalid_float",
            "field": "weight",
            "message": "weight must be a finite number.",
        }
    ]
}


def instrument():
    source = COMMON["FIXTURE"].read_text()
    marker = "    return weight"
    if source.count(marker) != 1:
        raise RuntimeError("Update the shipping entry counter.")
    return '_calls = open("calls", "ab", buffering=0)\n\n' + source.replace(
        marker, '    _calls.write(b"x")\n' + marker
    )


async def reject(session, url):
    async with session.post(
        url,
        data=b'{"weight":"10","international":true}',
        headers={"Content-Type": "application/json"},
        allow_redirects=False,
    ) as response:
        body = await response.read()
        if response.status != 400 or response.content_type != "application/json":
            return "wrong_rejection"
        try:
            return "ok" if json.loads(body) == ERROR else "wrong_correction"
        except ValueError:
            return "invalid_json"


async def run(root, args, invalid):
    # The server makes one valid startup request. Both workers finish with
    # another real quote to check the marker remains active after the load.
    calls = root / "calls"
    async with WARM["endpoint"]("json", root, args) as (
        session,
        url,
        worker,
        submit,
        check,
    ):
        WARM["check_worker"](worker, args.worker_cpus)
        row = {"load_average": os.getloadavg(), "startup_calls": calls.stat().st_size}
        for stage, seconds in (("warm", args.warmup), ("fixed", args.seconds)):
            before = calls.stat().st_size
            row[stage] = await HTTP["load"](
                session,
                url,
                worker,
                args.connections,
                args.rate * seconds,
                args.rate,
                request=reject if invalid else submit,
            )
            row[stage]["calls"] = calls.stat().st_size - before
            print(
                root.name,
                stage,
                row[stage]["outcomes"],
                row[stage]["calls"],
                flush=True,
            )
        row["recovery"] = await check(session, url)
        WARM["check_worker"](worker, args.worker_cpus)
        status = Path(f"/proc/{worker.pid}/status").read_text()
        row["peak_rss_kib"] = int(status.split("VmHWM:")[1].split()[0])
    row["total_calls"] = calls.stat().st_size
    return row


def correct(row, options, invalid):
    expected = 2
    for stage, duration in (("warm", "warmup"), ("fixed", "seconds")):
        count = options[duration] * options["rate"]
        calls = 0 if invalid else count
        if row[stage]["outcomes"] != {"ok": count} or row[stage]["calls"] != calls:
            return False
        expected += calls
    return (
        row["startup_calls"] == 1
        and row["recovery"] == "ok"
        and row["total_calls"] == expected
    )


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
            "invalid_weight.py",
            "warm_release.py",
            "form.py",
            "http.py",
            "compare.py",
        )
    }
    source = instrument()
    env["counted_sha256"] = hashlib.sha256(source.encode()).hexdigest()
    options = {k: v for k, v in vars(args).items() if k != "output"}
    report = {"options": options, "environment": env}
    passed = True
    with tempfile.TemporaryDirectory() as directory:
        for kind in ("invalid", "valid"):
            root = Path(directory) / kind
            root.mkdir()
            (root / "file.py").write_text(source)
            invalid = kind == "invalid"
            report[kind] = await run(root, args, invalid)
            passed &= correct(report[kind], options, invalid)
    args.output.write_bytes(
        gzip.compress(json.dumps(report, separators=(",", ":")).encode(), mtime=0)
    )
    return int(not passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker-cpus", nargs="+", type=int, required=True)
    parser.add_argument("--rate", type=int, default=1000)
    parser.add_argument("--connections", type=int, default=8)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if min(args.rate, args.connections, args.warmup, args.seconds) < 1 or set(
        args.worker_cpus
    ) & os.sched_getaffinity(0):
        parser.error("Use positive settings and separate client and worker CPUs.")
    sys.exit(asyncio.run(main(args)))
