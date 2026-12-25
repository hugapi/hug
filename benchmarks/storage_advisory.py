"""Check one opportunistic per-store writer lock, preserving SQLite admission."""

import argparse
import gzip
import hashlib
import json
import os
import platform
import runpy
import signal
import sqlite3
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from pathlib import Path
from threading import Lock
from time import perf_counter_ns as now
from unittest.mock import patch

PREVIOUS = Path(__file__).with_name("storage_lock.py")
CONTROL = runpy.run_path(str(PREVIOUS))
BASE = CONTROL["BASE"]
CURRENT = BASE["CURRENT"]
PROBE = BASE["Probe"]
WAIT = 0.25
BUDGET_MS = 5000


@contextmanager
def advisory(store):
    failures = []

    class Candidate(store._SQLite):
        def __init__(self, path):
            super().__init__(path)
            self.owner = os.getpid()
            self.mutex = Lock()

        def _add(self, *args):
            row = CURRENT.row
            row["waiting"] = now()
            local = self.owner == os.getpid()
            acquired = local and self.mutex.acquire(timeout=WAIT)
            try:
                row["granted" if acquired else "bypass" if local else "inherited"] = (
                    now()
                )
                return super()._add(*args)
            finally:
                if acquired:
                    self.mutex.release()

    original = PROBE.execute

    def begin(db, sql, *args):
        if sql != "BEGIN IMMEDIATE":
            return original(db, sql, *args)
        row = CURRENT.row
        if "begin" in row:
            raise RuntimeError("Repeated attempt")
        remaining = max(0, CONTROL["BUDGET_NS"] - (now() - row["waiting"])) // 1_000_000
        db.execute(f"PRAGMA busy_timeout={remaining}")
        try:
            result = original(db, sql)
        except sqlite3.OperationalError as error:
            failures.append(
                {
                    "code": error.sqlite_errorcode,
                    "name": error.sqlite_errorname,
                    "bypass": "bypass" in row,
                    "remaining_ms": remaining,
                }
            )
            raise
        db.execute(f"PRAGMA busy_timeout={BUDGET_MS}")
        return result

    with (
        patch.object(store, "_SQLite", Candidate),
        patch.object(PROBE, "execute", begin),
    ):
        yield failures


def fork_check(store, directory):
    """Fork before starting any client threads and without open SQLite handles."""
    with advisory(store):
        database = store.sqlite(directory / "inherited.sqlite3")
        records = database.collection("events", CONTROL["Item"])
        with database.mutex:
            child = os.fork()
            if not child:
                code = 3
                try:
                    signal.alarm(8)
                    row = CURRENT.row = {"ticket": 1}
                    with patch.object(
                        sqlite3, "connect", lambda p: BASE["CONNECT"](p, factory=PROBE)
                    ):
                        records.add(CONTROL["Item"](1))
                    code = 0 if "inherited" in row and "begin" in row else 2
                finally:
                    os._exit(code)
            if os.waitpid(child, 0)[1] != 0:
                raise RuntimeError("Child failed with an inherited mutex")
        if records.recent().items != (CONTROL["Item"](1),):
            raise RuntimeError("Wrong row after fork")
        return True


def check(run):
    # Reuse the unlocked audit because bypass may deliberately overlap holders.
    summary = CONTROL["check"](run | {"strategy": "direct"})
    held = []
    bypassed = 0
    for row in run["rows"]:
        if run["strategy"] == "direct":
            if any(k in row for k in ("waiting", "granted", "bypass")):
                raise ValueError("Unexpected direct lock")
            continue
        if run["strategy"] != "advisory" or ("granted" in row) == ("bypass" in row):
            raise ValueError("Ambiguous admission")
        end = row.get("granted", row.get("bypass"))
        if not row["start"] <= row["waiting"] <= end <= row["begin"]:
            raise ValueError("Invalid attempt interval")
        if "granted" in row:
            held.append((end, row["closed"]))
        else:
            if end - row["waiting"] < WAIT * 1e9:
                raise ValueError("Premature fallback")
            bypassed += 1
    previous = 0
    for start, end in sorted(held):
        if start < previous:
            raise ValueError("Overlapping mutex holders")
        previous = end
    return summary | {"bypassed": bypassed}


def compare(store, directory, strategy, writers, count):
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        total, idle = BASE["cpu"]()
        with advisory(store) if strategy == "advisory" else nullcontext():
            run = BASE["trial"](Path(tmp).resolve(), "default", writers, count)
        after, resting = BASE["cpu"]()
        run.update(strategy=strategy, cpu_busy=1 - (resting - idle) / (after - total))
        run["summary"] = check(run)
        return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if (
        sys.platform != "linux"
        or not sys.flags.isolated
        or not args.directory.is_dir()
        or args.output.exists()
    ):
        parser.error(
            "Use isolated Linux Python with a scratch directory and fresh output"
        )
    from hug import _native, store

    info = {
        "protocol": _native.PROTOCOL,
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cpus": sorted(os.sched_getaffinity(0)),
        "wait_ms": int(WAIT * 1000),
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                Path(__file__),
                PREVIOUS,
                CONTROL["CONTROL"],
                BASE["BOARD"],
                Path(store.__file__),
            )
        },
    }
    with tempfile.TemporaryDirectory(dir=args.directory) as tmp:
        forked = fork_check(store, Path(tmp).resolve())
    runs = []
    cases = [(1, 16), (16, 16), (16, 64)]
    for repeat in range(1 if args.smoke else 4):
        for writers, count in cases[repeat % 3 :] + cases[: repeat % 3]:
            for strategy in (
                ("advisory", "direct") if repeat % 2 else ("direct", "advisory")
            ):
                run = compare(store, args.directory, strategy, writers, count)
                runs.append(run)
                print(
                    strategy,
                    writers,
                    count,
                    round(run["summary"]["batch_ms"]),
                    run["summary"]["bypassed"],
                    flush=True,
                )
    blocked = []
    if not args.smoke:
        with tempfile.TemporaryDirectory(dir=args.directory) as tmp:
            blocked.append(CONTROL["external"](store, Path(tmp).resolve(), "direct"))
        with (
            tempfile.TemporaryDirectory(dir=args.directory) as tmp,
            advisory(store) as failures,
        ):
            result = CONTROL["external"](store, Path(tmp).resolve(), "direct")
            result.update(strategy="advisory", errors=failures)
            if len(failures) != 2 or any(
                e["code"] != sqlite3.SQLITE_BUSY for e in failures
            ):
                raise RuntimeError("Expected two native busy failures")
            blocked.append(result)
    report = {"metadata": info, "forked": forked, "runs": runs, "blocked": blocked}
    with args.output.open("xb") as output:
        output.write(
            gzip.compress(json.dumps(report, separators=(",", ":")).encode(), mtime=0)
        )


if __name__ == "__main__":
    main()
