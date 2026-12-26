"""Probe edit availability at irregular intervals on two installed Hug apps."""

import argparse
import gzip
import hashlib
import json
import math
import os
import random
import re
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from time import perf_counter_ns as now

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection, HTTPException

HERE = Path(__file__).resolve().parent
RELOAD = runpy.run_path(str(HERE / "reload.py"))
BOARD = HERE.parent / "examples/board/board.py"
TITLES = ("Post board", "Town board")
SEED = """
from app import create_post
for i in range(25):
    create_post("reader@example.org", f"parcel-{i:02}")
"""
MESSAGES = [f"parcel-{i:02}" for i in range(25)]


def rows(root):
    uri = (root / "board.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        data = db.execute(
            "SELECT id, collection, payload FROM hug_records ORDER BY id"
        ).fetchall()
    if [json.loads(payload)["text"] for _, _, payload in data] != MESSAGES:
        raise RuntimeError("Board seed or persisted messages changed")
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def classify(page, expected):
    if (
        "reader@example.org" in page
        or re.findall(r"parcel-\d+", page) != MESSAGES[-20:][::-1]
    ):
        return "wrong_rows"
    if not all(f'name="{field}"' in page for field in ("email", "text", "_hug_csrf")):
        return "missing_form"
    headings = re.findall(r"<h1\b[^>]*>([^<]*)</h1>", page)
    if headings == [TITLES[expected]]:
        return "correct"
    if headings == [TITLES[not expected]]:
        return "previous"
    return "wrong_heading"


def board_probe(port, expected):
    conn = HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        conn.request("GET", "/")
        response = conn.getresponse()
        body = response.read()
        if response.status != 200:
            return f"http_{response.status}"
        if response.headers.get_content_type() != "text/html":
            return "wrong_content_type"
        return classify(body.decode(), expected)
    except ConnectionRefusedError:
        return "refused"
    except TimeoutError:
        return "timeout"
    except ConnectionError:
        return "reset"
    except (HTTPException, OSError, ValueError) as exc:
        return type(exc).__name__
    finally:
        conn.close()


def save(target, source, child, port, probe, expected, pause_ms):
    time.sleep(pause_ms / 1000)
    temporary = target.with_suffix(".tmp")
    temporary.write_bytes(source)
    stamp = target.stat().st_mtime_ns
    os.utime(temporary, ns=(stamp, stamp))
    if (
        temporary.stat().st_mtime_ns != stamp
        or temporary.stat().st_size != target.stat().st_size
    ):
        raise RuntimeError("Expected unchanged source size and timestamp")
    observations = []
    start = now()
    temporary.replace(target)
    while child.poll() is None:
        status = probe(port, expected)
        elapsed = now() - start
        observations.append((elapsed, status))
        if elapsed >= RELOAD["DEADLINE_NS"]:
            outcome = "deadline"
            break
        if status not in RELOAD["TRANSIENT"]:
            outcome = status
            break
        time.sleep(0.005)
    else:
        outcome = "supervisor_exit"
    return {
        "pause_ms": pause_ms,
        "expected": expected,
        "observations": observations,
        "outcome": outcome,
    }


def summary(samples, count):
    complete = sorted(
        row["observations"][-1][0] for row in samples if row["outcome"] == "correct"
    )
    return {
        "completed": len(complete),
        "probes": Counter(
            status for row in samples for _, status in row["observations"]
        ),
        "edits_with_503": sum(
            any(status == "http_503" for _, status in row["observations"])
            for row in samples
        ),
        "elapsed_ms": {
            f"p{p}": complete[math.ceil(count * p / 100) - 1] / 1e6
            for p in (50, 95, 99)
            if len(complete) == count and count >= 100 / (100 - p)
        },
    }


def trial(root, board, pauses):
    if board:
        source = BOARD.read_text()
        if source.count(TITLES[0]) != 1:
            raise RuntimeError("Update the board title probe.")
        sources = [source.replace(TITLES[0], title).encode() for title in TITLES]
        probe = board_probe
    else:
        sources = [RELOAD["source"](value) for value in (False, True)]
        probe = RELOAD["probe"]
    report = {"source_sha256": [hashlib.sha256(data).hexdigest() for data in sources]}
    target = root / "app.py"
    target.write_bytes(sources[0])
    if board:
        subprocess.run(
            [sys.executable, "-B", "-c", SEED], cwd=root, check=True, timeout=15
        )
        report["before_sha256"] = rows(root)
    samples = []
    report["load_average"] = os.getloadavg()
    with RELOAD["supervisor"](root) as (child, port):
        if probe(port, False) != "correct":
            raise RuntimeError("Failed initial response check")
        for i, pause in enumerate(pauses):
            expected = i % 2 == 0
            result = save(
                target, sources[expected], child, port, probe, expected, pause
            )
            samples.append(result)
            if result["outcome"] != "correct":
                break
    if board:
        report["after_sha256"] = rows(root)
        if report["before_sha256"] != report["after_sha256"]:
            raise RuntimeError("Persisted board records changed during edits")
    return report | {"samples": samples, "summary": summary(samples, len(pauses))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--seed", type=int, default=315)
    options = parser.parse_args()
    if options.samples < 1:
        parser.error("Use at least one sample")
    for key in list(os.environ):
        if key.startswith(("HUG_", "PYTHON")):
            del os.environ[key]
    env = RELOAD["COMMON"]["environment"]()
    del env["commands"], env["expected_stdout"]
    env["drivers"] = {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        for name in ("reload_edits.py", "reload.py", "compare.py")
    }
    rng = random.Random(options.seed)
    pauses = [rng.randint(20, 220) for _ in range(options.samples)]
    report = {
        "environment": env,
        "seed": options.seed,
        "count": options.samples,
        "poll_ms": 5,
    }
    for kind in ("shipping", "board"):
        with tempfile.TemporaryDirectory() as work:
            report[kind] = trial(Path(work), kind == "board", pauses)
        stats = report[kind]["summary"]
        print(kind, stats, flush=True)
        options.output.write_bytes(gzip.compress(json.dumps(report).encode(), mtime=0))
        if stats["completed"] != options.samples:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
