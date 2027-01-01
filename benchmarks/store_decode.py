"""Compare an installed store with a trusted checkout on identical page reads."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import platform
import sqlite3
import statistics
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import distribution
from pathlib import Path
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
SIZES = (0, 1, 20, 100)
BLOCKS = 12
READS = 64


@dataclass
class Post:
    _email: str
    text: str
    created: datetime


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def results(data):
    for backend in ("memory", "sqlite"):
        for n in SIZES:
            blocks = data[backend][str(n)]
            medians = {"installed": [], "checkout": []}
            if len(blocks) != BLOCKS:
                raise ValueError("Incomplete trial")
            for i, block in enumerate(blocks):
                if list(block) != list(order(i)):
                    raise ValueError("Unexpected run order")
                for name, times in block.items():
                    if len(times) != READS or min(times) <= 0:
                        raise ValueError("Missing or invalid sample")
                    medians[name].append(statistics.median(times))
            before, after = medians.values()
            changes = [100 * (b / a - 1) for a, b in zip(before, after, strict=True)]
            print(
                backend,
                n,
                *(round(statistics.median(x) / 1000, 2) for x in (before, after)),
                round(statistics.median(changes), 1),
                sum(x < 0 for x in changes),
            )


def order(index):
    names = ("installed", "checkout")
    return names if index % 2 == 0 else names[::-1]


def measure(folder, modules, backend, n, project):
    stores = {
        key: (
            mod.memory() if backend == "memory" else mod.sqlite(folder / f"{n}.sqlite")
        ).collection("posts", Post)
        for key, mod in modules.items()
    }
    when = datetime(2026, 12, 25, tzinfo=UTC)
    posts = (
        [
            Post("reader@example.org", f"Book request #{i}: The Odyssey π", when)
            for i in range(101)
        ]
        if n
        else []
    )
    for key, store in stores.items():
        if backend == "sqlite" and key == "checkout":
            continue  # Both readers use the same populated database.
        for post in posts:
            store.add(post)
    expected = {
        "items": [
            {"text": p.text, "created": when.isoformat()} for p in reversed(posts[-n:])
        ],
        "next_cursor": str(102 - n) if n else None,
    }

    def batch(store, count):
        times = []
        for _ in range(count):
            start = perf_counter_ns()
            result = project(store.recent(limit=n or 20))
            times.append(perf_counter_ns() - start)
            if result != expected:
                raise RuntimeError("Wrong projected page")
        return times

    for store in stores.values():
        batch(store, 10)
    return [
        {name: batch(stores[name], READS) for name in order(i)} for i in range(BLOCKS)
    ]


def trial():
    import hug.store
    from hug._projection import compile_result

    path = HERE.parent / "python/_hug_dev/store.py"
    spec = importlib.util.spec_from_file_location("hug._candidate_store", path)
    candidate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(candidate)
    modules = {"installed": hug.store, "checkout": candidate}
    report = {
        "python": platform.python_version(),
        "system": platform.platform(),
        "sqlite_version": sqlite3.sqlite_version,
        "affinity": sorted(os.sched_getaffinity(0)),
        "wheel_sha256": json.loads(distribution("hug").read_text("direct_url.json"))[
            "archive_info"
        ]["hashes"]["sha256"],
        "driver_sha256": digest(__file__),
        "modules": {k: digest(m.__file__) for k, m in modules.items()},
        "load_before": os.getloadavg(),
    }
    project = compile_result(hug.Page[Post])
    with tempfile.TemporaryDirectory() as folder:
        for backend in ("memory", "sqlite"):
            report[backend] = {
                str(n): measure(Path(folder), modules, backend, n, project)
                for n in SIZES
            }
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.run:
        data = trial()
        args.run.write_bytes(
            gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
        )
    else:
        data = json.loads(gzip.decompress(args.check.read_bytes()))
    results(data)
