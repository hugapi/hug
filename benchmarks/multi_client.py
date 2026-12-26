"""Compare one and two local shipping clients at the same aggregate offered load."""

import argparse
import asyncio
import gzip
import hashlib
import json
import multiprocessing
import os
import runpy
import shutil
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import perf_counter_ns

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)  # Keep benchmarks/http.py behind the standard library.

import aiohttp
import psutil

HERE = Path(__file__).resolve().parent
RAMP = runpy.run_path(str(HERE / "capacity.py"))
WARM = RAMP["WARM"]
HTTP = WARM["HTTP"]


def run_client(pipe, url, cpus, slot, count, args):
    os.sched_setaffinity(0, cpus)
    if os.sched_getaffinity(0) != set(cpus):
        raise RuntimeError("Client affinity unavailable")
    asyncio.run(client(pipe, url, slot, count, args))


async def client(pipe, url, slot, count, args):
    rate = args.rate // count
    limit = args.connections // count
    process = psutil.Process()
    samples = {}
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(limit=limit),
        timeout=aiohttp.ClientTimeout(total=3),
        headers={"Accept-Encoding": "identity"},
    ) as session:
        pipe.send(sorted(os.sched_getaffinity(0)))
        for phase, seconds in (("warm", args.warmup), ("fixed", args.seconds)):
            metrics = await HTTP["load"](
                session,
                url,
                process,
                limit,
                seconds * rate,
                rate,
                start_ns=pipe.recv(),
                lane=slot,
                lanes=count,
            )
            samples[phase] = RAMP["score"](metrics)
            pipe.send(metrics)
        # Send the large arrays only after both clients have finished.
        if pipe.recv() == "collect":
            pipe.send(samples)


@contextmanager
def launch(url, cpus, slot, count, args):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=run_client, args=(child, url, cpus, slot, count, args))
    worker.start()
    child.close()
    try:
        yield parent
    finally:
        parent.close()
        worker.join(2)
        if worker.is_alive():
            worker.kill()
            worker.join()


def receive(pipe, timeout=15):
    if not pipe.poll(timeout):
        raise TimeoutError("Load client did not report its phase")
    return pipe.recv()


def combine(rows, clients, cpu, rss):
    if len(rows) != len(clients) or not clients:
        raise ValueError("Missing client measurements")
    # Stitch tickets in deadline order. Never average client percentiles.
    ordered = [row for batch in zip(*rows, strict=True) for row in batch]
    duration = max(c["duration_ns"] for c in clients)
    result = HTTP["summarize"](ordered, duration, cpu, rss)
    RAMP["score"](result)
    result["clients"] = clients
    return result, ordered


async def measure(root, args, masks, name):
    trial = {"name": name, "load_average": os.getloadavg()}
    phases = {}
    async with HTTP["server"]("hug", root, args.connections, args.worker_cpus) as (
        _,
        session,
        url,
        worker,
    ):
        WARM["check_worker"](worker, args.worker_cpus)
        with ExitStack() as stack:
            clients = [
                stack.enter_context(launch(url, mask, i, len(masks), args))
                for i, mask in enumerate(masks)
            ]
            trial["client_cpus"] = [receive(p) for p in clients]
            for key, seconds in (("warm", args.warmup), ("fixed", args.seconds)):
                cpu, rss = HTTP["resources"](worker)
                start = perf_counter_ns() + 200_000_000
                for p in clients:
                    p.send(start)
                metrics = [receive(p, seconds + 15) for p in clients]
                after, final = HTTP["resources"](worker)
                phases[key] = metrics, after - cpu, [rss, final]
            trial["recovery"] = await HTTP["post"](
                session, url, payload=b'{"weight":10}', expected=12.5
            )
            WARM["check_worker"](worker, args.worker_cpus)
            for p in clients:
                p.send("collect")
            samples = [receive(p) for p in clients]
    raw = {}
    for key, data in phases.items():
        trial[key], raw[key] = combine([s[key] for s in samples], *data)
    payload = json.dumps(raw, separators=(",", ":")).encode()
    trial["samples_sha256"] = hashlib.sha256(payload).hexdigest()
    (args.output / f"{name}.json.gz").write_bytes(gzip.compress(payload, 3, mtime=0))
    return trial


def validate(args):
    masks = [args.worker_cpus, args.client_cpus, args.second_cpus]
    if sum(map(len, masks)) != len(set().union(*masks)):
        raise ValueError("Reserve disjoint CPU sets for both clients and the worker.")
    if min(args.rate, args.warmup, args.seconds, args.pairs, args.connections) < 1 or (
        args.rate % 2 or args.connections % 2
    ):
        raise ValueError("Use positive settings with even total rate and connections.")


async def main(args):
    validate(args)
    for key in list(os.environ):
        if key.startswith("HUG_") or key in {"PYTHONHOME", "PYTHONPATH"}:
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    env = RAMP["COMMON"]["environment"]()
    del env["commands"], env["expected_stdout"]
    env["drivers"] = {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        for name in (
            "multi_client.py",
            "capacity.py",
            "warm_release.py",
            "form.py",
            "http.py",
            "compare.py",
        )
    }
    args.output.mkdir()
    report = {
        "environment": env,
        "options": {k: v for k, v in vars(args).items() if k != "output"},
        "runs": [],
    }
    with tempfile.TemporaryDirectory() as project:
        root = Path(project)
        shutil.copy(HTTP["FIXTURE"], root)
        sets = [[args.client_cpus], [args.client_cpus, args.second_cpus]]
        for i in range(args.pairs):
            for masks in sets:
                trial = await measure(root, args, masks, f"{i + 1}-{len(masks)}")
                report["runs"].append(trial)
                (args.output / "summary.json").write_text(
                    json.dumps(report, indent=2) + "\n"
                )
                phase = trial["fixed"]
                print(
                    trial["name"],
                    phase["outcomes"],
                    phase["total"],
                    phase["dispatch_delay"],
                    flush=True,
                )
                if trial["recovery"] != "ok" or any(
                    trial[key]["outcomes"] != {"ok": args.rate * seconds}
                    for key, seconds in (("warm", args.warmup), ("fixed", args.seconds))
                ):
                    return 1
            sets.reverse()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rate", type=int, default=13000)
    parser.add_argument("--connections", type=int, default=16)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--pairs", type=int, default=2)
    for role in ("worker", "client", "second"):
        parser.add_argument(f"--{role}-cpus", type=int, nargs="+", required=True)
    sys.exit(asyncio.run(main(parser.parse_args())))
