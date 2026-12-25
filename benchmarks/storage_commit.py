"""Measure SQLite write phases in a disposable, offline copy of the board."""

import argparse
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
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from time import perf_counter_ns as now
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "examples/board/board.py"
MODES = ("default", "wal", "wal_idle")
CONNECT = sqlite3.connect
CURRENT = threading.local()


class Probe(sqlite3.Connection):
    """Capture wall time including waits, without executing additional SQL here."""

    def execute(self, statement, *args):
        if statement != "BEGIN IMMEDIATE":
            return super().execute(statement, *args)
        row = CURRENT.row
        row["begin"] = now()
        result = super().execute(statement, *args)
        row["acquired"] = now()
        return result

    def __exit__(self, *args):
        row = CURRENT.row
        row["exit"] = now()
        result = super().__exit__(*args)
        row["committed"] = now()
        return result

    def close(self):
        row = CURRENT.row
        row["close"] = now()
        super().close()
        row["closed"] = now()


def settings(db):
    return {
        key: db.execute(f"PRAGMA {key}").fetchone()[0]
        for key in ("journal_mode", "synchronous", "busy_timeout", "wal_autocheckpoint")
    }


def prepare(path, mode):
    if mode not in MODES or path.exists():
        raise ValueError("Expected a new disposable database and a known mode")
    with closing(CONNECT(path)) as db:
        if mode != "default":
            db.execute("PRAGMA journal_mode=WAL")
    with closing(CONNECT(path)) as db:
        if mode != "default":
            db.execute("PRAGMA synchronous=FULL")
        config = settings(db)
        if config["journal_mode"] != ("delete" if mode == "default" else "wal"):
            raise ValueError("Unexpected SQLite journal mode")
        if config["synchronous"] != 2:
            raise ValueError("Need FULL synchronization for this comparison")
        return config


def metrics(rows):
    phases = {
        "total": ("start", "end"),
        "open": ("start", "begin"),
        "begin": ("begin", "acquired"),
        "work": ("acquired", "exit"),
        "commit": ("exit", "committed"),
        "close": ("close", "closed"),
    }
    for row in rows:
        events = [
            row[k]
            for k in (
                "start",
                "begin",
                "acquired",
                "exit",
                "committed",
                "close",
                "closed",
                "end",
            )
        ]
        if events[0] < 0 or events != sorted(events):
            raise ValueError("Invalid write interval")
    result = {}
    for name, (first, last) in phases.items():
        values = sorted((row[last] - row[first]) / 1e6 for row in rows)
        result[name] = {
            f"p{p}_ms": values[math.ceil(len(values) * p / 100) - 1] for p in (50, 95)
        }
    return result


def audit(db, count):
    observed = Counter()
    for (payload,) in db.execute(
        "SELECT payload FROM hug_records WHERE collection='posts'"
    ):
        post = json.loads(payload)
        observed[post["_email"], post["text"]] += 1
    expected = Counter(
        ("writer@example.invalid", str(ticket)) for ticket in range(-1, count)
    )
    if observed != expected:
        raise ValueError("Committed rows differ from submitted tickets")
    return count


def trial(directory, mode, writers, count):
    path = directory / "board.sqlite3"
    config = prepare(path, mode)
    previous = Path.cwd()
    try:
        os.chdir(directory)
        create = runpy.run_path(str(BOARD))["create_post"]
    finally:
        os.chdir(previous)

    def connect(filename):
        if filename != path:
            raise ValueError("Unexpected database path")
        db = CONNECT(filename, factory=Probe)
        if mode != "default":
            db.execute("PRAGMA synchronous=FULL")
        return db

    idle = CONNECT(path) if mode == "wal_idle" else None
    ready = threading.Barrier(writers)

    def write(ticket):
        row = CURRENT.row = {"ticket": ticket}
        row["start"] = now()
        create("writer@example.invalid", str(ticket))
        row["end"] = now()
        return row

    def writer(index):
        ready.wait(timeout=10)
        return [write(i) for i in range(index, count, writers)]

    try:
        with patch.object(sqlite3, "connect", connect):
            write(-1)
            if idle:
                idle.execute("SELECT count(*) FROM hug_records").fetchall()
            start = now()
            with ThreadPoolExecutor(max_workers=writers) as executor:
                rows = [
                    row
                    for batch in executor.map(writer, range(writers))
                    for row in batch
                ]
    finally:
        before = now()
        if idle:
            idle.close()
        final_close = now() - before if idle else 0
    elapsed = max(row["end"] for row in rows) - min(row["start"] for row in rows)
    for row in rows:
        for key in row.keys() - {"ticket"}:
            row[key] -= start
    with closing(CONNECT(path.as_uri() + "?mode=ro", uri=True)) as db:
        committed = audit(db, count)
    return {
        "mode": mode,
        "writers": writers,
        "settings": config,
        "rows": rows,
        "elapsed_ns": elapsed,
        "idle_close_ns": final_close,
        "committed": committed,
        "metrics": metrics(rows),
    }


def cpu():
    # Linux aggregate CPU ticks include both our work and unrelated use.
    with Path("/proc/stat").open() as source:
        ticks = [int(field) for field in source.readline().split()[1:9]]
    return sum(ticks), ticks[3] + ticks[4]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or args.output.exists() or not args.directory.is_dir():
        parser.error(
            "Use python -I with an existing scratch directory and new output path"
        )
    from hug import store

    info = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cpus": sorted(os.sched_getaffinity(0)),
        "hug": metadata.version("hug"),
        "sha256": {
            label: hashlib.sha256(path.read_bytes()).hexdigest()
            for label, path in (
                ("store", Path(store.__file__)),
                ("board", BOARD),
                ("driver", Path(__file__)),
            )
        },
    }
    runs = []
    cases = [(mode, writers) for writers in (1, 8) for mode in MODES]
    for repeat in range(1 if args.smoke else 3):
        offset = 2 * repeat
        for mode, writers in cases[offset:] + cases[:offset]:
            with tempfile.TemporaryDirectory(dir=args.directory) as tmp:
                started = datetime.now(UTC).isoformat()
                total, idle = cpu()
                run = trial(
                    Path(tmp).resolve(), mode, writers, 16 if args.smoke else 128
                )
                after, resting = cpu()
                run["started"] = started
                run["cpu_busy"] = 1 - (resting - idle) / (after - total)
                runs.append(run)
                print(
                    mode,
                    writers,
                    run["committed"],
                    round(run["cpu_busy"], 3),
                    flush=True,
                )
    with args.output.open("x") as destination:
        json.dump({"metadata": info, "runs": runs}, destination, separators=(",", ":"))


if __name__ == "__main__":
    main()
