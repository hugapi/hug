"""Compare SQLite's normal writer arbitration to one local mutex per Hug store."""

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
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier, Event, Lock
from time import perf_counter_ns as now
from unittest.mock import patch

CONTROL = Path(__file__).with_name("storage_commit.py")
BASE = runpy.run_path(str(CONTROL))
PROBE = BASE["Probe"]
CURRENT = BASE["CURRENT"]
BUDGET_NS = 5_000_000_000


@contextmanager
def variant(store, mode):
    """Change only the private test process, leaving _add's SQL and lifetime intact."""
    if mode == "direct":
        yield
        return
    if mode not in ("naive", "shared"):
        raise ValueError("Unknown locking strategy")

    class Serialized(store._SQLite):
        def __init__(self, path):
            super().__init__(path)
            self.mutex = Lock()

        def _add(self, *args):
            row = CURRENT.row
            row["waiting"] = now()
            if not self.mutex.acquire(timeout=5 if mode == "shared" else -1):
                raise sqlite3.OperationalError("Local writer busy")
            try:
                row["granted"] = now()
                return super()._add(*args)
            finally:
                self.mutex.release()

    original = PROBE.execute

    def begin(db, sql, *args):
        if sql != "BEGIN IMMEDIATE" or mode != "shared":
            return original(db, sql, *args)
        remaining = BUDGET_NS - (now() - CURRENT.row["waiting"])
        if remaining <= 0:
            raise sqlite3.OperationalError("Local writer busy")
        db.execute(f"PRAGMA busy_timeout={remaining // 1_000_000}")
        result = original(db, sql)
        db.execute("PRAGMA busy_timeout=5000")
        return result

    with (
        patch.object(store, "_SQLite", Serialized),
        patch.object(PROBE, "execute", begin),
    ):
        yield


def check(run):
    rows = run["rows"]
    count = run["committed"]
    if not rows or sorted(row["ticket"] for row in rows) != list(range(count)):
        raise ValueError("Missing or repeated submission")
    if run["settings"] != {
        "busy_timeout": 5000,
        "journal_mode": "delete",
        "synchronous": 2,
        "wal_autocheckpoint": 1000,
    }:
        raise ValueError("Unexpected database configuration")
    if BASE["metrics"](rows) != run["metrics"]:
        raise ValueError("Wrong per-phase times")
    locked = run["strategy"] == "shared"
    if locked:
        free = 0
        for row in sorted(rows, key=lambda r: r["granted"]):
            if not (
                row["start"] <= row["waiting"] <= row["granted"] <= row["begin"]
                and row["granted"] >= free
            ):
                raise ValueError("Local lock crossed another transaction")
            free = row["closed"]
    elif run["strategy"] != "direct":
        raise ValueError("Use direct or shared for measured batches")
    elapsed = max(row["end"] for row in rows) - min(row["start"] for row in rows)
    if run["elapsed_ns"] != elapsed:
        raise ValueError("Wrong batch duration")
    waits = sorted(
        (row["acquired"] - row.get("waiting", row["begin"])) / 1e6 for row in rows
    )
    return {
        "batch_ms": elapsed / 1e6,
        "acquisition_p95_ms": waits[math.ceil(0.95 * count) - 1],
        "max_ms": max(row["end"] - row["start"] for row in rows) / 1e6,
    }


@dataclass
class Item:
    ticket: int


def external(store, directory, mode):
    """Two blocked callers, one independent destination and no retries."""
    path = directory / "busy.sqlite3"
    with variant(store, mode):
        database = store.sqlite(path)
        first = database.collection("events", Item)
        second = database.collection("more", Item)
        CURRENT.row = {"ticket": -1}
        first.add(Item(-1))
        independent = store.sqlite(directory / "other.sqlite3").collection(
            "events", Item
        )
        barrier = Barrier(3)
        opened = Event()

        def connect(filename, **kwargs):
            if kwargs.get("uri"):
                return BASE["CONNECT"](filename, **kwargs)
            db = BASE["CONNECT"](filename, factory=PROBE)
            if filename == path:
                opened.set()
            return db

        def writer(collection, ticket):
            CURRENT.row = {"ticket": ticket}
            barrier.wait(timeout=10)
            start = now()
            try:
                collection.add(Item(ticket))
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", None)
                if code != sqlite3.SQLITE_BUSY and str(exc) != "Local writer busy":
                    raise
                return {"ns": now() - start, "native": code is not None}
            raise RuntimeError("Wrote through external lock")

        with ThreadPoolExecutor(2) as pool, closing(sqlite3.connect(path)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            with patch.object(sqlite3, "connect", connect):
                futures = [
                    pool.submit(writer, collection, i)
                    for i, collection in enumerate((first, second))
                ]
                barrier.wait(timeout=10)
                if not opened.wait(timeout=2):
                    raise RuntimeError("Busy path was not exercised")
                if first.recent().items != (Item(-1),):
                    raise RuntimeError("Read blocked during pending write")
                CURRENT.row = {"ticket": 2}
                start = now()
                independent.add(Item(2))
                other = now() - start
                calls = [f.result(timeout=13) for f in futures]
        if (
            first.recent().items != (Item(-1),)
            or second.recent().items
            or independent.recent().items != (Item(2),)
        ):
            raise RuntimeError("Incorrect rows after lock timeout")
        CURRENT.row = {"ticket": 3}
        second.add(Item(3))
        if second.recent().items != (Item(3),):
            raise RuntimeError("Writer did not recover")
        return {"strategy": mode, "failed": calls, "independent_ns": other}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or not args.directory.is_dir() or args.output.exists():
        parser.error("Use python -I with an existing scratch directory and new output")
    from hug import _native, store

    info = {
        "protocol": _native.PROTOCOL,
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cpus": sorted(os.sched_getaffinity(0)),
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), CONTROL, BASE["BOARD"], Path(store.__file__))
        },
    }
    runs = []
    cases = [(1, 16), (16, 16), (16, 64)]
    for repeat in range(1 if args.smoke else 4):
        for writers, count in cases[repeat % 3 :] + cases[: repeat % 3]:
            for strategy in (
                ("shared", "direct") if repeat % 2 else ("direct", "shared")
            ):
                with (
                    tempfile.TemporaryDirectory(dir=args.directory) as directory,
                    variant(store, strategy),
                ):
                    total, idle = BASE["cpu"]()
                    run = BASE["trial"](
                        Path(directory).resolve(), "default", writers, count
                    )
                    after, resting = BASE["cpu"]()
                    run.update(
                        strategy=strategy,
                        cpu_busy=1 - (resting - idle) / (after - total),
                    )
                    run["summary"] = check(run)
                    runs.append(run)
                    print(
                        writers,
                        count,
                        strategy,
                        round(run["summary"]["batch_ms"]),
                        flush=True,
                    )
    timeout = []
    if not args.smoke:
        for strategy in ("direct", "naive", "shared"):
            with tempfile.TemporaryDirectory(dir=args.directory) as directory:
                timeout.append(external(store, Path(directory).resolve(), strategy))
    report = {"metadata": info, "runs": runs, "timeouts": timeout}
    with args.output.open("xb") as output:
        output.write(
            gzip.compress(json.dumps(report, separators=(",", ":")).encode(), mtime=0)
        )


if __name__ == "__main__":
    main()
