"""Measure scheduled shipping requests alongside async waits and slow streams on Linux."""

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
from collections import Counter
from pathlib import Path
from time import perf_counter_ns as now

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

import aiohttp
import psutil

HERE = Path(__file__).resolve().parent
HTTP = runpy.run_path(str(HERE / "http.py"))
COMMON = HTTP["COMMON"]
SUPERVISOR = runpy.run_path(str(HERE / "reload.py"))["supervisor"]
APP = """import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import hug
from file import calculate_shipping

hug.post("/quote")(calculate_shipping)


@hug.post("/wait")
async def delayed(weight: float, international: bool = False):
    await asyncio.sleep(0.010)
    return calculate_shipping(weight, international)


@hug.stream("/events")
async def events(reader: int) -> AsyncIterator[str]:
    try:
        for i in range(100000):
            yield f"{reader}-{i}:" + "x" * 8192
        raise RuntimeError("Expected disconnect before exhaustion")
    finally:
        Path(f"closed-{reader}").touch()
"""


def summarize(samples, waiting):
    rows = [s for i, s in enumerate(samples) if (i % 4 == 0) == waiting]
    good = [s for s in rows if s and s[2] == "ok"]
    return {
        "outcomes": Counter(s[2] if s else "dropped" for s in rows),
        "scheduled": HTTP["percentiles"](s[0] + s[1] for s in good),
        "dispatch": HTTP["percentiles"](s[0] for s in good),
        "elapsed": HTTP["percentiles"](s[1] for s in good),
    }


async def delayed_or_fast(session, base, index, due):
    if index % 4:
        return await HTTP["post"](session, base + "/quote")
    start = now()
    status = await HTTP["post"](session, base + "/wait", b'{"weight":10}', 12.5)
    return "early" if status == "ok" and now() - start < 9_000_000 else status


async def consume(response, reader, index):
    expected = f'"{reader}-{index}:' + "x" * 8192 + '"\n'
    if response.status != 200 or await response.content.readline() != expected.encode():
        raise RuntimeError("Stream status, sequence or content mismatch")


async def trial(root, args, readers):
    command = [
        "taskset",
        "-c",
        ",".join(map(str, args.worker_cpus)),
        COMMON["HUG"],
        "dev",
        "app.py",
    ]
    with SUPERVISOR(root, command=command) as (process, port):
        parent = psutil.Process(process.pid)
        base = f"http://127.0.0.1:{port}"
        async with (
            aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(limit=args.connections),
                timeout=aiohttp.ClientTimeout(total=3),
                headers={"Accept-Encoding": "identity"},
            ) as session,
            aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=None, sock_read=4)
            ) as streams,
        ):

            async def phase(seconds):
                result = await HTTP["load"](
                    session,
                    base,
                    parent,
                    args.connections,
                    args.rate * seconds,
                    args.rate,
                    timed_request=delayed_or_fast,
                )
                for slow, key in ((False, "quote"), (True, "wait")):
                    result[key] = summarize(result["samples"], slow)
                return result

            output = {"readers": readers, "warm": await phase(args.warmup)}
            # A recursive process scan on each tick stalled the load generator
            # for several milliseconds. Check membership outside the timed phase.
            workers = [parent, *parent.children(recursive=True)]
            rss = []
            clients = []
            lines = [1] * readers
            for i in range(readers):
                response = await streams.get(f"{base}/events?reader={i}")
                await consume(response, i, 0)
                clients.append(response)

            start = now()

            async def observe():
                n = 1
                while True:
                    rss.append(
                        (now() - start, sum(p.memory_info().rss for p in workers))
                    )
                    await asyncio.sleep(0.25)
                    for reader, response in enumerate(clients):
                        await consume(response, reader, n)
                        lines[reader] += 1
                    n += 1

            monitor = asyncio.create_task(observe())
            try:
                output["fixed"] = await phase(args.seconds)
                if any((root / f"closed-{i}").exists() for i in range(readers)):
                    raise RuntimeError("Stream closed before client disconnect")
            finally:
                monitor.cancel()
                try:
                    await monitor
                except asyncio.CancelledError:
                    pass
                end = now()
                for response in clients:
                    response.close()
            if any(count < args.seconds * 3 for count in lines):
                raise RuntimeError("Stream monitoring fell behind")
            output["lines"] = lines

            async def closed(i):
                while not (root / f"closed-{i}").exists():
                    await asyncio.sleep(0.005)
                return now() - end

            async with asyncio.timeout(5):
                output["disconnect_ns"] = await asyncio.gather(
                    *(closed(i) for i in range(readers))
                )
            output["memory"] = rss
            output["recovery"] = await phase(1)
            if set(workers) != {parent, *parent.children(recursive=True)}:
                raise RuntimeError("Worker tree changed during trial")
            output["final_rss"] = HTTP["resources"](parent)[1]
            return output


async def main(args):
    for key in list(os.environ):
        if key.startswith("HUG_") or key in {"PYTHONHOME", "PYTHONPATH"}:
            del os.environ[key]
    env = COMMON["environment"]()
    del env["commands"], env["expected_stdout"]
    env["drivers"] = {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        for name in ("mixed.py", "http.py", "compare.py", "reload.py")
    }
    env["app_sha256"] = hashlib.sha256(APP.encode()).hexdigest()
    args.output.mkdir()
    bad = False
    for pair in range(args.pairs):
        for readers in (0, 2) if pair % 2 == 0 else (2, 0):
            with tempfile.TemporaryDirectory() as work:
                root = Path(work)
                shutil.copy(COMMON["FIXTURE"], root)
                (root / "app.py").write_text(APP)
                report = await trial(root, args, readers)
            for phase in ("warm", "fixed", "recovery"):
                bad |= set(report[phase]["outcomes"]) != {"ok"}
            report["environment"] = env
            report["pair"] = pair + 1
            report["position"] = 1 if readers == (pair % 2) * 2 else 2
            report["settings"] = {k: v for k, v in vars(args).items() if k != "output"}
            raw = json.dumps(report, separators=(",", ":")).encode()
            (args.output / f"{pair + 1}-{readers}.json.gz").write_bytes(
                gzip.compress(raw, mtime=0)
            )
            print(
                pair + 1,
                readers,
                report["fixed"]["quote"],
                report["fixed"]["wait"],
                flush=True,
            )
    return int(bad)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker-cpus", nargs="+", type=int, required=True)
    for name, value in {
        "rate": 1000,
        "connections": 16,
        "warmup": 10,
        "seconds": 60,
        "pairs": 5,
    }.items():
        parser.add_argument("--" + name, type=int, default=value)
    args = parser.parse_args()
    if set(args.worker_cpus) & os.sched_getaffinity(0) or any(
        v < 1 for v in vars(args).values() if isinstance(v, int)
    ):
        parser.error("Use positive counts and disjoint worker and client CPUs.")
    sys.exit(asyncio.run(main(args)))
