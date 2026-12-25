"""Run the shipped Hug-only JSON and HTML probes on separate Linux CPU sets."""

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
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

import aiohttp

FORM = runpy.run_path(str(Path(__file__).with_name("form.py")))
HTTP = FORM["HTTP"]
COMMON = HTTP["COMMON"]


@asynccontextmanager
async def endpoint(kind, root, args):
    if kind == "json":
        async with HTTP["server"]("hug", root, args.connections, args.worker_cpus) as (
            _,
            session,
            url,
            worker,
        ):
            yield (
                session,
                url,
                worker,
                HTTP["post"],
                partial(HTTP["post"], payload=b'{"weight":10}', expected=12.5),
            )
        return

    # Inherit the worker mask on exec. Restore the client thread before load.
    client = os.sched_getaffinity(0)
    os.sched_setaffinity(0, args.worker_cpus)
    try:
        async with FORM["server"](root) as (url, worker):
            os.sched_setaffinity(0, client)
            async with aiohttp.ClientSession(
                cookie_jar=aiohttp.CookieJar(unsafe=True),
                connector=aiohttp.TCPConnector(limit=args.connections),
                timeout=aiohttp.ClientTimeout(total=3),
                headers={"Accept-Encoding": "identity"},
            ) as session:
                request, recovery = await FORM["prepare"](session, url)
                yield session, url, worker, request, recovery
    finally:
        os.sched_setaffinity(0, client)


def check_worker(worker, cpus):
    if worker.children(recursive=True):
        raise RuntimeError("Expected a single worker")
    if any(os.sched_getaffinity(t.id) != set(cpus) for t in worker.threads()):
        raise RuntimeError("Unexpected worker CPU placement")


async def run(kind, root, args):
    async with endpoint(kind, root, args) as (session, url, worker, submit, check):
        check_worker(worker, args.worker_cpus)
        result = {"load_average": os.getloadavg()}
        for stage, seconds in (("warm", args.warmup), ("fixed", args.seconds)):
            result[stage] = await HTTP["load"](
                session,
                url,
                worker,
                args.connections,
                seconds * args.rate,
                args.rate,
                request=submit,
            )
        result["recovery"] = await check(session, url)
        check_worker(worker, args.worker_cpus)
        status = Path(f"/proc/{worker.pid}/status").read_text()
        result["peak_rss_kib"] = int(
            next(
                line.split()[1]
                for line in status.splitlines()
                if line.startswith("VmHWM:")
            )
        )
        return result


async def main(args):
    for key in list(os.environ):
        if key.startswith("HUG_") or key in {"PYTHONHOME", "PYTHONPATH"}:
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    env = COMMON["environment"]()
    del env["commands"], env["expected_stdout"]
    env["drivers"] = {
        name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ("warm_release.py", "http.py", "form.py", "compare.py")
    }
    options = {k: v for k, v in vars(args).items() if k != "output"}
    bad = False
    args.output.mkdir()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copy(COMMON["FIXTURE"], root)
        for index in range(args.pairs):
            order = ("json", "form") if index % 2 == 0 else ("form", "json")
            for kind in order:
                result = await run(kind, root, args)
                row = {
                    "environment": env,
                    "options": options,
                    "kind": kind,
                    "pair": index + 1,
                    **result,
                }
                raw = json.dumps(row, separators=(",", ":")).encode()
                (args.output / f"{index + 1}-{kind}.json.gz").write_bytes(
                    gzip.compress(raw, mtime=0)
                )
                for stage, seconds in (("warm", args.warmup), ("fixed", args.seconds)):
                    bad |= result[stage]["outcomes"] != {"ok": args.rate * seconds}
                bad |= result["recovery"] != "ok"
                print(
                    index + 1,
                    kind,
                    result["fixed"]["outcomes"],
                    result["fixed"]["total"],
                    flush=True,
                )
    return int(bad)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker-cpus", nargs="+", type=int, required=True)
    for name, value in {
        "connections": 8,
        "rate": 1000,
        "warmup": 10,
        "seconds": 60,
        "pairs": 5,
    }.items():
        parser.add_argument("--" + name, type=int, default=value)
    args = parser.parse_args()
    if min(v for v in vars(args).values() if isinstance(v, int)) < 1 or set(
        args.worker_cpus
    ) & os.sched_getaffinity(0):
        parser.error("Use positive counts and distinct client and worker CPU sets")
    sys.exit(asyncio.run(main(args)))
