"""Compare sync and async NDJSON delivery over loopback using an installed wheel."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter_ns

# Avoid benchmarks/http.py shadowing the standard library.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection

from hug import _native

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_runtime import HUG, server

APP = """from collections.abc import AsyncIterator, Iterator

import hug


@hug.stream("/sync/integers")
def integers(count: int) -> Iterator[int]:
    for i in range(count):
        yield i


@hug.stream("/async/integers")
async def async_integers(count: int) -> AsyncIterator[int]:
    for i in range(count):
        yield i


@hug.stream("/sync/strings")
def strings(count: int) -> Iterator[str]:
    for i in range(count):
        yield f"{i}:" + "x" * 8192


@hug.stream("/async/strings")
async def async_strings(count: int) -> AsyncIterator[str]:
    for i in range(count):
        yield f"{i}:" + "x" * 8192
"""
ROWS = {"integers": 10_000, "strings": 1_000}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprints():
    extension = Path(_native.__file__).resolve()
    root = extension.parent
    sources = {
        path.relative_to(root).as_posix(): digest(path)
        for path in sorted(root.rglob("*.py"))
    }
    return {
        "binary": digest(HUG),
        "extension": digest(extension),
        "python_sources": sources,
        "source_manifest": hashlib.sha256(
            json.dumps(sources, sort_keys=True).encode()
        ).hexdigest(),
        "fixture": hashlib.sha256(APP.encode()).hexdigest(),
        "driver": digest(__file__),
        "server_helper": digest(sys.modules[server.__module__].__file__),
    }


def drain(host, style, shape, count):
    path = f"/{style}/{shape}?count={count}"
    conn = HTTPConnection(host, timeout=15)
    size = 0
    try:
        start = perf_counter_ns()
        conn.request("GET", path)
        with conn.getresponse() as response:
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/x-ndjson"
            ):
                raise RuntimeError(
                    f"{path} returned {response.status} {response.reason}"
                )
            for i in range(count):
                line = response.readline()
                if i == 0:
                    first = perf_counter_ns()
                expected = (
                    f"{i}\n" if shape == "integers" else f'"{i}:' + "x" * 8192 + '"\n'
                )
                if line != expected.encode("ascii"):
                    raise RuntimeError(f"{path} missing or invalid row {i}")
                size += len(line)
            if response.read(1):
                raise RuntimeError(f"{path} had excess data")
            end = perf_counter_ns()
    finally:
        conn.close()
    return {
        "style": style,
        "shape": shape,
        "rows": count,
        "ordered": True,
        "body_bytes": size,
        "first_ms": (first - start) / 1e6,
        "wall_ms": (end - start) / 1e6,
    }


def trial(root, number):
    order = ("sync", "async") if number % 2 else ("async", "sync")
    rows = []
    start = perf_counter_ns()
    with server(root, "events.py", dev=True) as host:
        for shape in ROWS:
            for style in order:
                drain(host, style, shape, 10)
        for shape, count in ROWS.items():
            for style in order:
                rows.append(drain(host, style, shape, count))
    return {
        "trial": number,
        "trial_wall_ms": (perf_counter_ns() - start) / 1e6,
        "requests": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("Use at least one trial.")
    before = fingerprints()
    start = perf_counter_ns()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "events.py").write_bytes(APP.encode())
        trials = [trial(root, i + 1) for i in range(args.trials)]
    elapsed = perf_counter_ns() - start
    if before != fingerprints():
        raise RuntimeError("Benchmark inputs changed during the run.")
    summary = {}
    for shape in ROWS:
        for style in ("sync", "async"):
            matched = [
                row
                for run in trials
                for row in run["requests"]
                if row["shape"] == shape and row["style"] == style
            ]
            summary[f"{style}/{shape}"] = {
                key: median(row[key] for row in matched)
                for key in ("first_ms", "wall_ms")
            }
    print(
        json.dumps(
            {
                "hug": version("hug"),
                "python": sys.version,
                "platform": platform.platform(),
                "affinity": sorted(os.sched_getaffinity(0))
                if hasattr(os, "sched_getaffinity")
                else None,
                "sha256": before,
                "trials": trials,
                "median": summary,
                "total_wall_ms": elapsed / 1e6,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
