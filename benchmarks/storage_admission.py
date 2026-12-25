"""Compare direct writer dispatch with a bounded, single-writer FIFO."""

import argparse
import gzip
import hashlib
import json
import math
import os
import platform
import runpy
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns as now
from time import sleep
from unittest.mock import patch

CONTROL = Path(__file__).with_name("storage_commit.py")
BASE = runpy.run_path(str(CONTROL))
CAPACITY = 8
RATE = 120


class Dispatch:
    def __init__(self, executor, write, bounded):
        self.executor = executor
        self.write = write
        self.bounded = bounded
        self.pending = 0
        self.rows = []
        self.lock = threading.Lock()

    def _run(self, row):
        row["start"] = now()
        try:
            self.write(row)
        finally:
            with self.lock:
                self.pending -= 1
                row["release"] = now()

    def submit(self, ticket, due=None):
        entry = now()
        with self.lock:
            row = {
                "ticket": ticket,
                "due": entry if due is None else due,
                "entry": entry,
                "decision": now(),
            }
            self.rows.append(row)
            if self.bounded and self.pending >= CAPACITY:
                row["rejected"] = now()
                return None
            self.pending += 1
            future = self.executor.submit(self._run, row)
            future.add_done_callback(lambda _: row.update(done=now()))
            return future


def exercise(write, clients, bounded, count):
    start = now()
    with ThreadPoolExecutor(max_workers=1 if bounded else clients or CAPACITY) as pool:
        dispatch = Dispatch(pool, write, bounded)
        if clients:
            barrier = threading.Barrier(clients)

            def caller(index):
                barrier.wait(timeout=10)
                for ticket in range(index, count, clients):
                    future = dispatch.submit(ticket)
                    if future is None:
                        raise ValueError("Unexpected closed-loop rejection")
                    future.result()

            with ThreadPoolExecutor(max_workers=clients) as callers:
                list(callers.map(caller, range(clients)))
        else:
            futures = []
            for ticket in range(count):
                due = start + ticket * 10**9 // RATE
                remaining = due - now()
                if remaining > 0:
                    sleep(remaining / 1e9)
                future = dispatch.submit(ticket, due)
                if future is not None:
                    futures.append(future)
            for future in futures:
                future.result()
    for row in dispatch.rows:
        for key in row.keys() - {"ticket"}:
            row[key] -= start
    return dispatch.rows


def p95(rows, first, last):
    values = sorted((r[last] - r[first]) / 1e6 for r in rows)
    return values[math.ceil(0.95 * len(rows)) - 1] if values else None


def summarize(rows, commits, bounded):
    if sorted(r["ticket"] for r in rows) != list(range(len(rows))):
        raise ValueError("Duplicate or missing ticket")
    accepted = [r for r in rows if "rejected" not in r]
    rejected = [r for r in rows if "rejected" in r]
    tickets = [r["ticket"] for r in accepted]
    if not tickets or sorted(tickets) != sorted(commits):
        raise ValueError("Wrong committed ticket set")
    if bounded and commits != tickets:
        raise ValueError("Wrong commit order")
    releases = []
    for row in rows:
        releases = [end for end in releases if end > row["decision"]]
        if ("rejected" in row) != (bounded and len(releases) >= CAPACITY):
            raise ValueError("Inconsistent admission decision")
        if "release" in row:
            releases.append(row["release"])
    if any("start" in r or r["rejected"] < r["entry"] for r in rejected):
        raise ValueError("Rejected ticket entered writer or has invalid timing")
    for row in accepted:
        keys = [
            "due",
            "entry",
            "decision",
            "start",
            "begin",
            "acquired",
            "exit",
            "committed",
            "closed",
            "release",
            "done",
        ]
        stamps = [row[k] for k in keys]
        if sorted(stamps) != stamps:
            raise ValueError("Invalid phase order")
    return {
        "committed": len(accepted),
        "rejected": len(rejected),
        "reject_p95_ms": p95(rejected, "entry", "rejected"),
        "dispatch_lag_p95_ms": p95(rows, "due", "entry"),
        "queue_p95_ms": p95(accepted, "entry", "start"),
        "begin_p95_ms": p95(accepted, "begin", "acquired"),
        "total_p95_ms": p95(accepted, "due", "done"),
        "total_max_ms": max(r["done"] - r["due"] for r in accepted) / 1e6,
        "elapsed_ms": (
            max(r.get("done", r.get("rejected")) for r in rows)
            - min(r["due"] for r in rows)
        )
        / 1e6,
    }


def trial(directory, mode, clients, bounded, count):
    path = directory / "board.sqlite3"
    config = BASE["prepare"](path, mode)
    previous = Path.cwd()
    try:
        os.chdir(directory)
        create = runpy.run_path(str(BASE["BOARD"]))["create_post"]
    finally:
        os.chdir(previous)

    def connect(filename):
        if filename != path:
            raise ValueError("Unexpected database path")
        db = BASE["CONNECT"](filename, factory=BASE["Probe"])
        if mode != "default":
            db.execute("PRAGMA synchronous=FULL")
        return db

    def write(row):
        BASE["CURRENT"].row = row
        create("writer@example.invalid", str(row["ticket"]))

    with patch.object(sqlite3, "connect", connect):
        write({"ticket": -1})
        idle = BASE["CONNECT"](path) if mode == "wal_idle" else None
        try:
            if idle:
                idle.execute("SELECT count(*) FROM hug_records").fetchall()
            rows = exercise(write, clients, bounded, count)
        finally:
            before = now()
            if idle:
                idle.close()
            idle_close = now() - before if idle else 0
    with closing(BASE["CONNECT"](path.as_uri() + "?mode=ro", uri=True)) as db:
        commits = []
        for (payload,) in db.execute(
            "SELECT payload FROM hug_records WHERE collection='posts' ORDER BY id"
        ):
            post = json.loads(payload)
            ticket = int(post["text"])
            if post["_email"] != "writer@example.invalid" or post["text"] != str(
                ticket
            ):
                raise ValueError("Wrong committed message")
            commits.append(ticket)
        if commits.pop(0) != -1:
            raise ValueError("Missing seed")
    return {
        "mode": mode,
        "clients": clients,
        "bounded": bounded,
        "settings": config,
        "idle_close_ns": idle_close,
        "summary": summarize(rows, commits, bounded),
        "rows": rows,
        "commits": commits,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or args.output.exists() or not args.directory.is_dir():
        parser.error("Use python -I with an existing scratch directory and new output")
    from hug import store

    metadata = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cpus": sorted(os.sched_getaffinity(0)),
        "capacity": CAPACITY,
        "rate": RATE,
        "sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (Path(__file__), CONTROL, BASE["BOARD"], Path(store.__file__))
        },
    }
    runs = []
    cases = [(mode, clients) for clients in (1, 8, 0) for mode in BASE["MODES"]]
    for repeat in range(1 if args.smoke else 3):
        offset = 3 * repeat
        for mode, clients in cases[offset:] + cases[:offset]:
            for bounded in (True, False) if repeat % 2 else (False, True):
                with tempfile.TemporaryDirectory(dir=args.directory) as tmp:
                    started = datetime.now(UTC).isoformat()
                    total, idle = BASE["cpu"]()
                    run = trial(
                        Path(tmp).resolve(),
                        mode,
                        clients,
                        bounded,
                        16 if args.smoke else 128,
                    )
                    after, resting = BASE["cpu"]()
                    run["started"] = started
                    run["cpu_busy"] = 1 - (resting - idle) / (after - total)
                    runs.append(run)
                    print(
                        mode, clients, bounded, run["summary"]["committed"], flush=True
                    )
    with args.output.open("xb") as output:
        data = json.dumps(
            {"metadata": metadata, "runs": runs}, separators=(",", ":")
        ).encode()
        output.write(gzip.compress(data, mtime=0))


if __name__ == "__main__":
    main()
