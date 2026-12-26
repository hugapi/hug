"""Compare one-worker local shipping APIs on Hug and FastAPI (HOPE 315/323)."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import runpy
import signal
import socket
import sys
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from importlib import metadata
from pathlib import Path
from time import perf_counter_ns as now

# Direct invocation would otherwise shadow the standard library http package.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

import aiohttp
import psutil

COMMON = runpy.run_path(str(Path(__file__).with_name("compare.py")))
FIXTURE = COMMON["FIXTURE"]
PAYLOAD = b'{"weight":10,"international":true}'
ROUTE = "/calculate-shipping"
ADAPTER = """from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from file import calculate_shipping

app = FastAPI()

class Package(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    weight: float
    international: bool = False

@app.post("/calculate-shipping")
def quote(package: Package) -> float:
    return calculate_shipping(package.weight, package.international)
"""
OPTIONS = (
    "--host 127.0.0.1 --port {port} --workers 1 --loop asyncio --log-level warning"
)
COMMANDS = {
    "hug": "hug serve calculate_shipping",
    "uvicorn": f"python -m uvicorn {OPTIONS} --no-access-log --http httptools app:app",
    "granian": f"python -m granian {OPTIONS} --interface asgi --http 1 app:app",
}


def percentiles(samples):
    values = sorted(samples)
    return {
        f"p{p}_ms": values[math.ceil(len(values) * p / 100) - 1] / 1e6
        for p in (50, 95, 99)
        if len(values) >= 100 / (100 - p)
    }


async def post(session, url, payload=PAYLOAD, expected=45):
    async with session.post(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        allow_redirects=False,
    ) as response:
        body = await response.read()
        if response.content_type != "application/json":
            return "wrong_content_type"
        if expected is None:
            return (
                "ok"
                if response.status in (400, 422) and b"weight" in body
                else "wrong_rejection"
            )
        if response.status != 200:
            return f"http_{response.status}"
        try:
            result = json.loads(body)
        except ValueError:
            return "invalid_json"
        return (
            "ok"
            if type(result) in (float, int) and result == expected
            else "wrong_value"
        )


@asynccontextmanager
async def server(name, cwd, connections, server_cpus, probe=False):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    command = COMMANDS[name].format(port=port).split()
    command[0] = str(COMMON["HUG"]) if name == "hug" else sys.executable
    if server_cpus:
        command[:0] = ["taskset", "--cpu-list", ",".join(map(str, server_cpus))]
    url = f"http://127.0.0.1:{port}{ROUTE}"
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(limit=connections),
        timeout=aiohttp.ClientTimeout(total=3),
        headers={"Accept-Encoding": "identity"},
    ) as session:
        start = now()
        proc = await asyncio.create_subprocess_exec(
            *command, cwd=cwd, start_new_session=True, stdout=asyncio.subprocess.PIPE
        )
        try:
            async with asyncio.timeout(15):
                if name == "hug":
                    origin = (await proc.stdout.readline()).decode().strip()
                    if not origin.startswith("http://127.0.0.1:"):
                        raise RuntimeError(
                            f"Hug failed to announce its address: {origin!r}"
                        )
                    url = origin.rstrip("/") + ROUTE
                while proc.returncode is None:
                    try:
                        result = (
                            await post(session, url, b'{"weight":"10"}', None)
                            if probe
                            else await post(session, url)
                        )
                        if result != "ok":
                            raise RuntimeError(
                                f"{name} first response failed: {result}"
                            )
                        break
                    except aiohttp.ClientConnectorError:
                        await asyncio.sleep(0.001)
                else:
                    raise RuntimeError(
                        f"{name} exited during startup: {proc.returncode}"
                    )
            yield now() - start, session, url, psutil.Process(proc.pid)
        finally:
            if proc.returncode is None:
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except TimeoutError:
                os.killpg(proc.pid, signal.SIGKILL)
                await proc.wait()


def resources(parent):
    cpu, rss = 0, 0
    for process in [parent, *parent.children(recursive=True)]:
        times = process.cpu_times()
        cpu += times.user + times.system
        rss += process.memory_info().rss
    return cpu, rss


async def load(
    session,
    url,
    parent,
    connections,
    count,
    rate=None,
    *,
    request=post,
    timed_request=None,
    start_ns=None,
    lane=0,
    lanes=1,
):
    """Issue fixed deadlines or keep every connection busy during a burst.

    A timed callback also receives the ticket index and scheduled perf_counter_ns
    timestamp (dispatch time for a burst) to align intermediate measurements.
    For independent clients, rate and count are per process. Lane i takes
    every lanes-th ticket starting at i on the same monotonic clock.
    """
    if timed_request is not None and request is not post:
        raise ValueError("Choose one request callback.")
    if not 0 <= lane < lanes or (lanes > 1 and (start_ns is None or not rate)):
        raise ValueError("Use a shared start and fixed rate for interleaved clients.")
    offset = lane * 10**9 // lanes
    tickets = iter(range(count))
    samples = [None] * count

    async def worker():
        for index in tickets:
            if rate:
                due = start + (index * 10**9 + offset) // rate
                while (remaining := due - now()) > 0:
                    # Avoid the selector's millisecond rounding at 1,000 requests/s.
                    await asyncio.sleep(max(0, remaining / 1e9 - 0.001))
                if now() >= end:
                    return
            dispatched = now()
            try:
                if timed_request is None:
                    status = await request(session, url)
                else:
                    status = await timed_request(
                        session, url, index, due if rate else dispatched
                    )
            except (aiohttp.ClientError, TimeoutError) as exc:
                status = type(exc).__name__
            done = now()
            samples[index] = (
                dispatched - due if rate else 0,
                done - dispatched,
                status,
            )

    cpu, rss = resources(parent)
    start = now() if start_ns is None else start_ns
    if start_ns is not None and now() >= start:
        raise RuntimeError("Client missed the shared start.")
    end = start + count * 10**9 // rate if rate else None
    await asyncio.gather(*(worker() for _ in range(connections)))
    if end and now() < end:
        await asyncio.sleep((end - now()) / 1e9)
    duration = now() - start
    cpu_after, rss_after = resources(parent)
    return summarize(samples, duration, cpu_after - cpu, [rss, rss_after])


def summarize(samples, duration, cpu, rss):
    counts = Counter(item[2] if item else "dropped" for item in samples)
    good = [item for item in samples if item and item[2] == "ok"]
    return {
        "outcomes": counts,
        "duration_ns": duration,
        "successes_per_second": counts["ok"] * 1e9 / duration,
        "cpu_ms_per_success": cpu * 1000 / len(good) if good else None,
        "rss_before_after": rss,
        "dispatch_delay": percentiles(item[0] for item in good),
        "request": percentiles(item[1] for item in good),
        "total": percentiles(delay + elapsed for delay, elapsed, _ in good),
        "samples": samples,
    }


def order(index):
    names = list(COMMANDS)
    offset = index % len(names)
    names = names[offset:] + names[:offset]
    return names[::-1] if (index // len(names)) % 2 else names


async def measure(root, args):
    source = FIXTURE.read_text()
    marked = source.replace(
        "    return weight", '    open("called", "w").close()\n    return weight'
    )
    if source == marked:
        raise RuntimeError("Update the shipping rejection probe")
    for name in COMMANDS:
        cwd = root / name
        cwd.mkdir()
        if name != "hug":
            (cwd / "app.py").write_text(ADAPTER)
        script = cwd / "file.py"
        script.write_text(marked)
        async with server(name, cwd, 1, args.server_cpus, probe=True) as (
            _,
            session,
            url,
            _,
        ):
            marker = cwd / "called"
            if (
                marker.exists()
                or await post(session, url, b'{"weight":10}', 12.5) != "ok"
                or not marker.exists()
            ):
                raise RuntimeError(f"{name} failed validation or default-value probe")
            marker.unlink()
        script.write_text(source)
    launches, runs = [], []
    for i in range(args.launches):
        row = {}
        for name in order(i):
            async with server(name, root / name, 1, args.server_cpus) as (elapsed, *_):
                row[name] = elapsed
        launches.append(row)
    for i in range(args.repeat):
        row = {}
        for name in order(i):
            print(f"Run {i + 1}: {name}", file=sys.stderr)
            async with server(
                name, root / name, args.connections, args.server_cpus
            ) as (
                _,
                session,
                url,
                parent,
            ):
                client = session, url, parent, args.connections
                warm = await load(*client, args.warmup * args.rate, args.rate)
                fixed = await load(*client, args.seconds * args.rate, args.rate)
                burst = await load(*client, args.burst)
                recovery = await post(session, url, b'{"weight":10}', 12.5)
                row[name] = {
                    "warm": warm,
                    "fixed": fixed,
                    "burst": burst,
                    "recovery": recovery,
                }
        runs.append(row)
    startup = {name: percentiles(row[name] for row in launches) for name in COMMANDS}
    return {"launch_ns": launches, "startup": startup, "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key, default in {
        "launches": 100,
        "repeat": 5,
        "warmup": 10,
        "seconds": 60,
        "rate": 1000,
        "connections": 8,
        "burst": 10000,
    }.items():
        parser.add_argument("--" + key, default=default, type=int)
    parser.add_argument(
        "--server-cpus",
        type=int,
        nargs="+",
        help="Linux CPU IDs for server processes only",
    )
    args = parser.parse_args()
    if args.server_cpus:
        if not hasattr(os, "sched_getaffinity") or min(args.server_cpus) < 0:
            parser.error("Use nonnegative CPU IDs on Linux")
        if set(args.server_cpus) & os.sched_getaffinity(0):
            parser.error("Pin the client to separate CPUs with taskset first")
    if min(v for v in vars(args).values() if type(v) is int) < 1:
        parser.error("All options must be positive")
    for key in list(os.environ):
        if key.startswith(("UVICORN_", "GRANIAN_", "HUG_")) or key in {
            "PYTHONPATH",
            "PYTHONHOME",
        }:
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    env = COMMON["environment"]()
    del env["expected_stdout"]
    package = metadata.distribution("hug").locate_file("hug")
    env.update(
        package_sha256={
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(package.iterdir())
            if path.suffix in (".py", ".so")
        },
        commands=COMMANDS,
        harness_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    with tempfile.TemporaryDirectory() as work:
        results = asyncio.run(measure(Path(work), args))
    print(
        json.dumps(
            dict(environment=env, options=vars(args), **results), separators=(",", ":")
        )
    )


if __name__ == "__main__":
    main()
