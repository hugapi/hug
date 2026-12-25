"""Measure an atomic shipping edit through the first correct response (HOPE 315)."""

import argparse
import hashlib
import json
import math
import os
import runpy
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns as now
from urllib.parse import urlsplit

# Keep benchmarks/http.py from shadowing the standard library on direct invocation.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection, HTTPException

COMMON = runpy.run_path(str(Path(__file__).with_name("compare.py")))
COMMAND = [str(COMMON["HUG"]), "dev", "app.py"]
ROUTE = "/calculate-shipping"
BODY = b'{"weight":10}'
EXPECTED = {False: 12.5, True: 45.0}
DEADLINE_NS = 10_000_000_000
TRANSIENT = {"previous", "refused", "reset", "timeout", "http_503"}


def source(international):
    original = COMMON["FIXTURE"].read_text(encoding="utf-8")
    default = "international: bool = False"
    if original.count(default) != 1:
        raise ValueError("Update the shipping fixture and expected responses together.")
    code = original.replace(default, f"international: bool = {international!s:<5}")
    return f'import hug\n\n@hug.post("{ROUTE}")\n{code}'.encode()


@contextmanager
def supervisor(root, *, command=None, shutdown=signal.SIGTERM):
    out, err = root / "out", root / "err"
    with out.open("wb") as stdout, err.open("wb") as stderr:
        child = subprocess.Popen(
            COMMAND if command is None else command,
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
        )
        try:
            deadline = now() + DEADLINE_NS
            while child.poll() is None and now() < deadline:
                line = out.read_bytes().partition(b"\n")
                if line[1]:
                    address = urlsplit(line[0].decode().strip())
                    if address.hostname != "127.0.0.1" or not address.port:
                        raise RuntimeError("Expected a local Hug development server")
                    yield child, address.port
                    return
                time.sleep(0.005)
            raise RuntimeError("Supervisor startup failed: " + err.read_text()[-1000:])
        finally:
            if child.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(child.pid)],
                        stdout=subprocess.DEVNULL,
                        check=True,
                    )
                else:
                    child.send_signal(shutdown)
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise


def probe(port, expected):
    conn = HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        conn.request("POST", ROUTE, BODY, {"Content-Type": "application/json"})
        response = conn.getresponse()
        body = response.read()
        if response.status != 200:
            return f"http_{response.status}"
        if response.headers.get_content_type() != "application/json":
            return "wrong_content_type"
        value = json.loads(body)
        if type(value) in (float, int):
            if value == EXPECTED[expected]:
                return "correct"
            if value == EXPECTED[not expected]:
                return "previous"
        return "wrong_value"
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


def measure(child, port, root, international, payload, poll_ms):
    target = root / "app.py"
    temporary = root / "next.tmp"
    temporary.write_bytes(payload)
    stamp = target.stat().st_mtime_ns
    os.utime(temporary, ns=(stamp, stamp))
    start = now()
    temporary.replace(target)
    counts = Counter()
    while child.poll() is None:
        outcome = probe(port, international)
        elapsed = now() - start
        counts[outcome] += 1
        if elapsed >= DEADLINE_NS:
            result = "deadline"
            break
        if outcome == "correct":
            result = "correct"
            break
        if outcome not in TRANSIENT:
            result = "invalid_response"
            break
        time.sleep(poll_ms / 1000)
    else:
        elapsed = now() - start
        result = "supervisor_exit"
    return {
        "default": international,
        "expected": EXPECTED[international],
        "elapsed_ns": elapsed,
        "result": result,
        "probes": counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--poll-ms", type=int, default=5)
    args = parser.parse_args()
    if args.samples < 1 or not 1 <= args.poll_ms <= 1000:
        parser.error("Use at least one sample and a poll interval of 1–1000 ms.")

    env = COMMON["environment"]()
    del env["expected_stdout"], env["commands"]
    sources = {key: source(key) for key in EXPECTED}
    env.update(
        command=["hug", *COMMAND[1:]],
        request=f"POST {ROUTE} {BODY.decode()}",
        harness_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        source_sha256={
            key: hashlib.sha256(value).hexdigest() for key, value in sources.items()
        },
    )
    samples = []
    probes = Counter()
    with tempfile.TemporaryDirectory(prefix="hug reload ") as folder:
        root = Path(folder)
        (root / "app.py").write_bytes(sources[False])
        with supervisor(root) as (child, port):
            initial = probe(port, False)
            if initial != "correct":
                raise RuntimeError(f"Initial shipping request failed: {initial}")
            for index in range(args.samples):
                current = index % 2 == 0
                row = measure(
                    child, port, root, current, sources[current], args.poll_ms
                )
                samples.append(row)
                probes.update(row["probes"])
                if row["result"] != "correct":
                    # Continuing after a failed save could count a stale reply as correct.
                    break

    durations = sorted(s["elapsed_ns"] for s in samples if s["result"] == "correct")
    n = len(durations)
    summary = {
        f"p{p}_ms": durations[math.ceil(n * p / 100) - 1] / 1e6
        for p in (50, 95, 99)
        if n >= 100 / (100 - p) and n == args.samples
    }
    print(
        json.dumps(
            {
                "environment": env,
                "options": vars(args),
                "summary": summary,
                "completed_saves": n,
                "probes": probes,
                "samples": samples,
            },
            indent=2,
        )
    )
    return int(n != args.samples)


if __name__ == "__main__":
    sys.exit(main())
