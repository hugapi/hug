"""Compare idle Linux worker memory with bounded and growing audit lists."""

import argparse
import hashlib
import json
import os
import runpy
import socket
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

# Keep benchmarks/http.py from shadowing the standard library.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection

LOAD = runpy.run_path(str(Path(__file__).with_name("overload.py")))
CAPACITY = LOAD["CAPACITY"]

# Share the write, quote and asset implementation. Both modes return only
# this round's entries. An early, late or duplicated write fails the audit.
PREFIX, MARKER, _ = LOAD["APP"].partition('@hug.get("/audit")')
if not MARKER:
    raise RuntimeError("Review the changed overload fixture")
APP = (
    PREFIX
    + """
import sys
import time
keep = os.path.exists("keep")
offset = 0

@hug.get("/audit")
def audit():
    global offset
    # A detached caller has no HTTP response to wait for. Never clear its
    # ticket while it is still inside the callback.
    deadline = time.monotonic() + 2
    while True:
        with lock:
            if len(started) == len(committed):
                break
        if time.monotonic() >= deadline:
            raise RuntimeError("Held writes did not drain")
        time.sleep(0.005)
    with lock:
        seen, done = sorted(started[offset:]), sorted(committed[offset:])
        if keep:
            offset = len(started)
        else:
            started.clear()
            committed.clear()
        return {
            "worker": os.getpid(),
            "started": seen,
            "committed": done,
            "history": [len(started), len(committed)],
            "list_bytes": sys.getsizeof(started) + sys.getsizeof(committed),
        }

hug.assets("/assets", directory="public")
"""
)


def fingerprints():
    result = LOAD["fingerprints"]()
    result["helpers"]["overload.py"] = result["driver"]
    result["driver"] = LOAD["PROFILE"]["digest"](__file__)
    result["fixture"] = hashlib.sha256(APP.encode()).hexdigest()
    return result


def snapshot(pid):
    proc = Path(f"/proc/{pid}")
    status = LOAD["memory"](pid)
    if not status or "VmHWM" not in status or "VmRSS" not in status:
        raise RuntimeError("Need worker VmRSS and VmHWM in Linux procfs")
    rollup = {
        key: int(value.split()[0])
        for line in (proc / "smaps_rollup").read_text().splitlines()
        for key, _, value in [line.partition(":")]
        if key in ("Rss", "Anonymous", "Private_Clean", "Private_Dirty")
    }
    return {
        **status,
        "rss_kib": rollup["Rss"],
        "anonymous_kib": rollup["Anonymous"],
        "private_kib": rollup["Private_Clean"] + rollup["Private_Dirty"],
        "fds": len(list((proc / "fd").iterdir())),
        "threads": len(list((proc / "task").iterdir())),
    }


def check_audit(port, worker, number, keep, *, after_quiet=False):
    record = LOAD["audit"](port)
    end = number * CAPACITY
    expected = [] if after_quiet else list(range(max(0, end - CAPACITY), end))
    if (
        record["worker"] != worker
        or record["started"] != expected
        or record["committed"] != expected
        or record["history"] != [end if keep else 0] * 2
    ):
        raise RuntimeError(f"Worker or write history changed in round {number}")
    return record


def cycle(pool, port, worker, listener, args, number, keep, *, duration=1, sample=None):
    capture = sample or (lambda: snapshot(worker))
    held = []
    with ExitStack() as stack:
        for ticket in range((number - 1) * CAPACITY, number * CAPACITY):
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            stack.callback(conn.close)
            LOAD["write"](conn, ticket, hold=True)
            gate = stack.enter_context(listener.accept()[0])
            gate.settimeout(5)
            if gate.recv(4, socket.MSG_WAITALL) != ticket.to_bytes(4):
                raise RuntimeError("Expected callback did not enter")
            held.append((ticket, conn, gate))
        # All writes have already started. Losing a client must neither free
        # its running slot nor cause that write to be retried.
        for _, conn, _ in held[: args.disconnect]:
            conn.close()
        load = LOAD["phase"](
            pool, port, worker, args, duration, number=number - 1, sample=sample
        )
        if load["errors"] and sample is None:
            raise RuntimeError(load["routes"])
        full = capture()
        release = time.perf_counter_ns()
        for _, _, gate in held:
            gate.sendall(b"+")
        for ticket, conn, _ in held[args.disconnect :]:
            with conn.getresponse() as response:
                if (
                    response.status != 200
                    or response.headers.get_content_type() != "application/json"
                    or response.read() != str(ticket).encode()
                ):
                    raise RuntimeError("Incorrect held write")
    if LOAD["probe"](port, "quote", 0, time.perf_counter_ns())[1] != "ok":
        raise RuntimeError("Quote unavailable after drain")
    recovery = time.perf_counter_ns() - release
    record = check_audit(port, worker, number, keep)
    drained = capture()
    time.sleep(args.idle)
    return {
        "round": number,
        "held": {
            "offered": CAPACITY,
            "confirmed_by_http": CAPACITY - args.disconnect,
            "disconnected": args.disconnect,
            "verified_commits": len(record["committed"]),
        },
        "load": load["routes"],
        "audit": record,
        "full": full,
        "drained": drained,
        "idle": capture(),
        **(
            {
                "errors": load["errors"],
                "samples": load["samples"],
                "during": load["worker_kib"],
                "recovery_ns": recovery,
            }
            if sample
            else {}
        ),
    }


def trial(root, args, keep):
    (root / "app.py").write_bytes(APP.encode())
    if keep:
        (root / "keep").touch()
    (root / "public").mkdir()
    (root / "public/site.css").write_bytes(LOAD["CSS"])
    start = time.monotonic()
    with socket.socket() as listener, ThreadPoolExecutor(LOAD["CLIENTS"]) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        (root / "port").write_text(str(listener.getsockname()[1]))
        with LOAD["SUPERVISOR"](root) as (_, port):
            worker = LOAD["audit"](port)["worker"]
            warmup = LOAD["phase"](pool, port, worker, args, 2)
            if warmup["errors"]:
                raise RuntimeError(warmup["routes"])
            check_audit(port, worker, 0, keep)
            warm = snapshot(worker)
            rounds = [
                cycle(pool, port, worker, listener, args, i, keep)
                for i in range(1, args.rounds + 1)
            ]
            quiet = []
            for _ in range(args.tail):
                time.sleep(1)
                quiet.append(snapshot(worker))
            # Only after the final snapshot, test the same worker for
            # unexpected late starts or commits, including refused tickets.
            final = check_audit(port, worker, args.rounds, keep, after_quiet=True)
    return {
        "mode": "growing" if keep else "bounded",
        "warm": warm,
        "rounds": rounds,
        "quiet": quiet,
        "after_quiet": final,
        "elapsed_seconds": time.monotonic() - start,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=30)
    parser.add_argument("--rate", type=int, default=150)
    parser.add_argument("--idle", type=int, default=1)
    parser.add_argument("--tail", type=int, default=10)
    parser.add_argument(
        "--disconnect",
        type=int,
        default=0,
        help="Close this many of the 16 held HTTP clients before each overload phase.",
    )
    parser.add_argument("--growing-first", action="store_true")
    args = parser.parse_args()
    if not (
        sys.platform == "linux"
        and 1 <= args.rounds <= 300
        and 3 <= args.rate <= 500
        and 1 <= args.idle <= 60
        and 1 <= args.tail <= 300
        and 0 <= args.disconnect < CAPACITY
    ):
        parser.error(
            "Use Linux, rounds 1–300, rate 3–500, idle 1–60, tail 1–300 and disconnect 0–15."
        )
    hashes = fingerprints()
    env = LOAD["PROFILE"]["environment"]()
    env.update(commands={"dev": ["hug", "dev", "app.py"]}, loadavg=os.getloadavg())
    runs = []
    for keep in (args.growing_first, not args.growing_first):
        with tempfile.TemporaryDirectory() as folder:
            runs.append(trial(Path(folder), args, keep))
    if hashes != fingerprints():
        raise RuntimeError("Installed build or driver changed during measurement")
    print(
        json.dumps(
            {
                "environment": env,
                "sha256": hashes,
                "options": vars(args),
                "trials": runs,
            }
        )
    )


if __name__ == "__main__":
    main()
