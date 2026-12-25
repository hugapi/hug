"""Exercise a full Hug callback pool, asset isolation and recovery (POSIX)."""

import argparse
import hashlib
import json
import math
import os
import runpy
import socket
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import BoundedSemaphore
from time import perf_counter_ns as now

# benchmarks/http.py would otherwise shadow the standard library.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection, HTTPException

PROFILE = runpy.run_path(str(Path(__file__).with_name("profile.py")))
SUPERVISOR = runpy.run_path(str(Path(__file__).with_name("reload.py")))["supervisor"]
CAPACITY = 16
CLIENTS = 8
SECOND = 1_000_000_000
CSS = b"body { color: navy }"
APP = """import os
import socket
import threading
import hug

lock = threading.Lock()
started = []
committed = []
gate_port = int(open("port").read())

@hug.post("/write")
def write(ticket: int, hold: bool = False):
    with lock:
        started.append(ticket)
    if hold:
        with socket.create_connection(("127.0.0.1", gate_port), timeout=180) as gate:
            gate.sendall(ticket.to_bytes(4))
            if gate.recv(1) != b"+":
                raise RuntimeError("Benchmark gate closed")
    with lock:
        committed.append(ticket)
    return ticket

@hug.get("/quote")
def quote(weight: float, international: bool = False):
    return weight * (4.50 if international else 1.25)

@hug.get("/audit")
def audit():
    with lock:
        return {"worker": os.getpid(), "started": sorted(started), "committed": sorted(committed)}

hug.assets("/assets", directory="public")
"""


def fingerprints():
    hashes = PROFILE["fingerprints"]()
    digest = PROFILE["digest"]
    hashes.update(
        fixture=hashlib.sha256(APP.encode()).hexdigest(),
        driver=digest(__file__),
        helpers={
            n: digest(Path(__file__).with_name(n))
            for n in ("profile.py", "reload.py", "compare.py")
        },
    )
    return hashes


def memory(pid):
    try:
        return {
            k: int(v.split()[0])
            for line in Path(f"/proc/{pid}/status").read_text().splitlines()
            for k, _, v in [line.partition(":")]
            if k in ("VmRSS", "VmHWM")
        } or None
    except OSError:
        return None


def audit(port):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/audit")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Audit unavailable ({response.status})")
        return json.loads(response.read())
    finally:
        conn.close()


def write(conn, ticket, hold=False):
    conn.request(
        "POST",
        "/write",
        json.dumps({"ticket": ticket, "hold": hold}),
        {"Content-Type": "application/json"},
    )


def probe(port, route, ticket, due):
    start = now()
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        mime = "application/json"
        if route == "asset":
            conn.request("GET", "/assets/site.css")
            expected, mime = CSS, "text/css"
        elif route == "quote":
            conn.request("GET", "/quote?weight=10&international=true")
            expected = b"45.0"
        else:
            write(conn, ticket)
            expected = str(ticket).encode()
        response = conn.getresponse()
        body = response.read()
        end = now()
        if response.status == 503:
            outcome = (
                "refusal"
                if (
                    response.headers.get_content_type() == "application/json"
                    and "did not start" in json.loads(body)["error"]
                )
                else "invalid_503"
            )
        elif response.status != 200:
            outcome = f"http_{response.status}"
        elif body != expected or response.headers.get_content_type() != mime:
            outcome = "invalid_200"
        else:
            outcome = "ok"
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as error:
        end = now()
        outcome = type(error).__name__
    finally:
        conn.close()
    return route, outcome, start - due, end - due


def distribution(samples):
    values = sorted(samples)
    return (
        {
            "max": values[-1],
            **{
                f"p{p}": values[math.ceil(len(values) * p / 100) - 1]
                for p in (50, 95, 99)
                if len(values) >= 100 / (100 - p)
            },
        }
        if values
        else {}
    )


def phase(
    pool, port, worker, args, duration, number=None, release=None, *, sample=None
):
    saturated = number is not None
    routes = ("quote", "asset", "write") if saturated else ("quote", "asset")
    scheduled = duration * args.rate
    available = BoundedSemaphore(getattr(args, "clients", CLIENTS))
    tasks = []
    rss = []
    start = now()
    for i in range(scheduled):
        due = start + i * SECOND // args.rate
        delay = due - now()
        if delay > 0:
            time.sleep(delay / SECOND)
        route = routes[i % len(routes)]
        if available.acquire(blocking=False):
            # Negative IDs belong exclusively to attempts during saturation.
            task = pool.submit(
                probe, port, route, -((number or 0) * scheduled + i + 1), due
            )
            task.add_done_callback(lambda _: available.release())
            tasks.append(task)
        else:
            tasks.append(None)
        if i % args.rate == 0:
            rss.append(sample() if sample else memory(worker))
    rows = [
        task.result() if task else (routes[i % len(routes)], "client_drop", None, None)
        for i, task in enumerate(tasks)
    ]
    results = {}
    errors = 0
    for route in routes:
        subset = [r for r in rows if r[0] == route]
        counts = Counter(r[1] for r in subset)
        expected = "refusal" if saturated and route != "asset" else "ok"
        errors += len(subset) - counts[expected]
        results[route] = {
            "offered": len(subset),
            "outcomes": counts,
            "latency_ns": distribution([r[3] for r in subset if r[1] == expected]),
        }
    result = {
        "offered": scheduled,
        "errors": errors,
        "routes": results,
        "dispatch_lag_ns": distribution([r[2] for r in rows if r[2] is not None]),
        "worker_kib": rss,
        "samples": rows,
    }
    if release is not None:
        completions = [
            start - release + i * SECOND // args.rate + r[3]
            for i, r in enumerate(rows)
            if r[:2] == ("quote", "ok")
        ]
        result["first_quote_ns"] = min(completions, default=None)
    return result


def cycle(pool, port, worker, listener, args, number):
    held = []
    with ExitStack() as stack:
        for ticket in range(number * CAPACITY, (number + 1) * CAPACITY):
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            stack.callback(conn.close)
            write(conn, ticket, hold=True)
            gate = stack.enter_context(listener.accept()[0])
            gate.settimeout(5)
            if gate.recv(4, socket.MSG_WAITALL) != ticket.to_bytes(4):
                raise RuntimeError("Expected callback did not enter")
            held.append((ticket, conn, gate))
        overload = phase(pool, port, worker, args, args.seconds, number=number)
        release = now()
        for _, _, gate in held:
            gate.sendall(b"+")
        recovery = phase(pool, port, worker, args, args.recovery, release=release)
        for ticket, conn, _ in held:
            response = conn.getresponse()
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
                or response.read() != str(ticket).encode()
            ):
                raise RuntimeError("Incorrect held write result")
    records = audit(port)
    expected = list(range((number + 1) * CAPACITY))
    exact = records == {"worker": worker, "started": expected, "committed": expected}
    return {
        "held_writes": len(held),
        "exact_audit": exact,
        "after_kib": memory(worker),
        "overload": overload,
        "recovery": recovery,
        "errors": overload["errors"] + recovery["errors"] + int(not exact),
    }


def run(root, args):
    (root / "app.py").write_bytes(APP.encode())
    (root / "public").mkdir()
    (root / "public/site.css").write_bytes(CSS)
    with socket.socket() as listener, ThreadPoolExecutor(CLIENTS) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        (root / "port").write_text(str(listener.getsockname()[1]))
        with SUPERVISOR(root) as (_, port):
            worker = audit(port)["worker"]
            warmup = phase(pool, port, worker, args, args.warmup)
            rounds = [
                cycle(pool, port, worker, listener, args, i) for i in range(args.rounds)
            ]
    return {
        "warmup": warmup,
        "rounds": rounds,
        "errors": warmup["errors"] + sum(r["errors"] for r in rounds),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--rate", type=int, default=100)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--recovery", type=int, default=2)
    args = parser.parse_args()
    if os.name != "posix" or not (
        1 <= args.rounds <= 20
        and 3 <= args.rate <= 1000
        and 1 <= args.seconds <= 90
        and 1 <= args.warmup <= 60
        and 1 <= args.recovery <= 60
    ):
        parser.error(
            "Use POSIX, rounds 1–20, rate 3–1000, seconds 1–90, warmup/recovery 1–60."
        )
    before = fingerprints()
    env = PROFILE["environment"]()
    env.update(
        commands={"dev": ["hug", "dev", "app.py"]}, loadavg_before=os.getloadavg()
    )
    with tempfile.TemporaryDirectory() as folder:
        report = run(Path(folder), args)
    if before != fingerprints():
        raise RuntimeError("Build or driver changed during benchmark")
    report.update(environment=env, sha256=before, options=vars(args), clients=CLIENTS)
    print(json.dumps(report))
    return int(report["errors"] > 0)


if __name__ == "__main__":
    sys.exit(main())
