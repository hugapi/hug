"""Verify or measure CPU-bound Python on independent Linux Hug workers."""

import argparse
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack, contextmanager
from pathlib import Path
from queue import Empty, SimpleQueue
from time import perf_counter_ns as now

# Keep benchmarks/http.py from shadowing the standard library.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection, HTTPException

HERE = Path(__file__).resolve().parent
SECOND = 1_000_000_000
APP = """import os

def sum_squares(ticket: int, terms: int) -> list[int]:
    total = 0
    for number in range(1, terms + 1):
        total += number * number
    return [os.getpid(), ticket, total]
"""
LOAD = runpy.run_path(str(HERE / "overload.py"))
PROFILE = LOAD["PROFILE"]


def verify(status, mime, body, pid, ticket, n):
    if mime != "application/json":
        return "wrong_type"
    try:
        result = json.loads(body)
    except ValueError:
        return "invalid_json"
    if status == 503 and isinstance(result, dict):
        message = result.get("error")
        if isinstance(message, str) and "did not start" in message:
            return "refused"
    if status != 200:
        return f"http_{status}"
    expected = [pid, ticket, n * (n + 1) * (2 * n + 1) // 6]
    if result != expected or any(type(x) is not int for x in result):
        return "wrong_result"
    return "ok"


def request(conn, pid, ticket, terms):
    n = terms + ticket % 17
    try:
        conn.request(
            "POST",
            "/sum-squares",
            json.dumps({"ticket": ticket, "terms": n}),
            {"Content-Type": "application/json", "Accept-Encoding": "identity"},
        )
        with conn.getresponse() as response:
            body = response.read()
            return verify(
                response.status,
                response.headers.get_content_type(),
                body,
                pid,
                ticket,
                n,
            )
    except (HTTPException, OSError) as error:
        conn.close()
        return type(error).__name__


def resources(pid):
    proc = Path("/proc") / str(pid)
    # After the final ')' field 3 is process state, 14/15 are utime/stime.
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    memory = LOAD["memory"](pid)
    if not memory or "VmRSS" not in memory or "VmHWM" not in memory:
        raise RuntimeError("Need worker VmRSS and VmHWM from Linux procfs")
    return {
        "cpu_ticks": int(fields[11]) + int(fields[12]),
        "rss_kib": memory["VmRSS"],
        "peak_kib": memory["VmHWM"],
    }


def schedule(pool, slots, count, rate, terms):
    """No backlog. Reserve one of this worker's connections at the due time."""

    samples = [(None, None, "client_late")] * count

    def send(available, slot, ticket, due):
        start = now()
        try:
            if start < end:
                status = request(*slot, ticket, terms)
                samples[ticket] = start - due, now() - due, status
        finally:
            available.put(slot)

    tasks = set()
    start = now()
    end = start + count * SECOND // rate
    for i in range(count):
        due = start + i * SECOND // rate
        remaining = due - now()
        if remaining > 0:
            time.sleep(remaining / SECOND)
        available = slots[i % len(slots)]
        if now() >= end:
            break
        try:
            slot = available.get_nowait()
        except Empty:
            samples[i] = None, None, "client_drop"
        else:
            tasks.add(pool.submit(send, available, slot, i, due))
        # Keep the raw measurements, not one Future per offered request.
        if len(tasks) >= 256:
            done, tasks = wait(tasks, timeout=0)
            for task in done:
                task.result()
    for task in tasks:
        task.result()
    if now() < end:
        time.sleep(max(0, end - now()) / SECOND)
    return samples, now() - start


def phase(pool, slots, pids, args, seconds):
    before = [resources(pid) for pid in pids]
    cpu = time.process_time_ns()
    samples, duration = schedule(
        pool, slots, seconds * args.rate, args.rate, args.terms
    )
    client = time.process_time_ns() - cpu
    after = [resources(pid) for pid in pids]
    ticks = sum(
        b["cpu_ticks"] - a["cpu_ticks"] for a, b in zip(before, after, strict=True)
    )
    counts = Counter(status for _, _, status in samples)
    good = [elapsed for _, elapsed, status in samples if status == "ok"]
    distribution = LOAD["distribution"]
    return {
        "offered": len(samples),
        "outcomes": counts,
        "per_worker": [
            Counter(row[2] for row in samples[i :: len(pids)]) for i in range(len(pids))
        ],
        "duration_ns": duration,
        "successes_per_second": len(good) * SECOND / duration,
        "cpu_ms_per_success": ticks * 1000 / os.sysconf("SC_CLK_TCK") / len(good)
        if good
        else None,
        "client_cpu_ns": client,
        "before": before,
        "after": after,
        "scheduled_to_verified_ns": distribution(good),
        "dispatch_to_verified_ns": distribution(
            [elapsed - delay for delay, elapsed, status in samples if status == "ok"]
        ),
        "dispatch_lag_ns": distribution(
            [delay for delay, _, _ in samples if delay is not None]
        ),
        "refusal_ns": distribution(
            [elapsed for _, elapsed, status in samples if status == "refused"]
        ),
        "all_verified": len(good) == len(samples),
        "samples": samples,
    }


@contextmanager
def worker(root, command):
    with tempfile.TemporaryFile() as out:
        child = subprocess.Popen(
            command,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=out,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )
        try:
            deadline = time.monotonic() + 10
            while child.poll() is None and time.monotonic() < deadline:
                line = os.pread(out.fileno(), 128, 0)
                match = re.fullmatch(rb"http://127\.0\.0\.1:(\d+)/\n", line)
                if match:
                    yield child.pid, int(match[1])
                    return
                time.sleep(0.01)
            raise RuntimeError("No loopback address from hug serve")
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
                raise


def trial(root, command, width, args):
    with ExitStack() as stack:
        workers = [stack.enter_context(worker(root, command)) for _ in range(width)]
        pids = [pid for pid, _ in workers]
        if len(set(pids)) != width or len({port for _, port in workers}) != width:
            raise RuntimeError("Expected unique workers and ports")
        slots = []
        for i, (pid, port) in enumerate(workers):
            available = SimpleQueue()
            for _ in range(args.connections // width):
                conn = HTTPConnection("127.0.0.1", port, timeout=3)
                stack.callback(conn.close)
                available.put((conn, pid))
            slots.append(available)
            # Untimed preflight against the same pool as the scheduled load.
            slot = available.get_nowait()
            outcome = request(*slot, i, args.terms)
            available.put(slot)
            if outcome != "ok":
                raise RuntimeError(f"Worker {i} health check failed: {outcome}")
        masks = [sorted(os.sched_getaffinity(pid)) for pid in pids]
        if args.server_cpus and any(mask != sorted(args.server_cpus) for mask in masks):
            raise RuntimeError("Worker affinity differs from the requested set")
        result = {"workers": width, "worker_affinity": masks, "preflight": True}
        if args.measure:
            with ThreadPoolExecutor(args.connections) as pool:
                result["warmup"] = phase(pool, slots, pids, args, args.warmup)
                result["fixed"] = phase(pool, slots, pids, args, args.seconds)
            recovery = []
            for i, (pid, port) in enumerate(workers):
                conn = HTTPConnection("127.0.0.1", port, timeout=3)
                stack.callback(conn.close)
                recovery.append(request(conn, pid, i, args.terms))
            result["recovery"] = recovery
            result["all_verified"] = recovery == ["ok"] * width and all(
                result[k]["all_verified"] for k in ("warmup", "fixed")
            )
        return result


def fingerprints():
    hashes = PROFILE["fingerprints"]()
    hashes.update(
        driver=PROFILE["digest"](__file__),
        fixture=hashlib.sha256(APP.encode()).hexdigest(),
        helpers={
            name: PROFILE["digest"](HERE / name)
            for name in ("profile.py", "overload.py", "reload.py", "compare.py")
        },
    )
    return hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--measure",
        action="store_true",
        help="Run scheduled loads after preflight. Default: check one request per worker only.",
    )
    parser.add_argument(
        "--workers", type=int, choices=[1, 2, 4], nargs="+", default=[1, 2, 4]
    )
    parser.add_argument("--connections", type=int, default=16)
    parser.add_argument("--terms", type=int, default=50_000)
    parser.add_argument("--server-cpus", type=int, nargs="+")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--rate", type=int, default=100)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("This driver uses Linux procfs and CPU affinity.")
    if (
        len(set(args.workers)) != len(args.workers)
        or not 1 <= args.connections <= 128
        or any(args.connections % n for n in args.workers)
    ):
        parser.error(
            "Choose distinct worker counts with 1–128 connections divided evenly among them."
        )
    if not (
        1 <= args.terms <= 1_000_000
        and 1 <= args.repeat <= 20
        and 1 <= args.rate <= 10_000
        and 1 <= args.warmup <= 300
        and 1 <= args.seconds <= 600
    ):
        parser.error(
            "Use terms 1–1000000, repeat 1–20, rate 1–10000, warmup 1–300, seconds 1–600."
        )
    if args.measure and (
        min(args.warmup, args.seconds) * args.rate < max(args.workers)
        or args.rate * (args.warmup + args.seconds) * args.repeat * len(args.workers)
        > 2_000_000
    ):
        parser.error(
            "Offer at least one ticket per worker in each phase, and at most 2 million overall."
        )
    prefix = []
    if args.server_cpus:
        if min(args.server_cpus) < 0 or len(set(args.server_cpus)) != len(
            args.server_cpus
        ):
            parser.error("Choose distinct non-negative server CPUs.")
        prefix = ["taskset", "--cpu-list", ",".join(map(str, args.server_cpus))]
    environment = PROFILE["environment"]()
    environment["commands"] = {"worker": [*prefix, "hug", "serve", "sum_squares"]}
    command = [*prefix, str(PROFILE["HUG"]), "serve", "sum_squares"]
    environment["clock_ticks_per_second"] = os.sysconf("SC_CLK_TCK")
    hashes = fingerprints()
    runs = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "file.py").write_text(APP, encoding="utf-8")
        for i in range(args.repeat if args.measure else 1):
            offset = i % len(args.workers)
            for width in args.workers[offset:] + args.workers[:offset]:
                runs.append(trial(root, command, width, args))
    if fingerprints() != hashes:
        raise RuntimeError("Installed build or driver changed during measurement")
    valid = all(run.get("all_verified", True) for run in runs)
    json.dump(
        {
            "environment": environment,
            "sha256": hashes,
            "options": vars(args),
            "runs": runs,
            "valid": valid,
        },
        sys.stdout,
    )
    print()
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
