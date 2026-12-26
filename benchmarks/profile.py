"""Measure warm loopback HTTP latency with and without local profiling (POSIX)."""

import argparse
import hashlib
import json
import math
import os
import platform
import re
import select
import signal
import subprocess
import sys
import sysconfig
import tempfile
from importlib import metadata
from itertools import permutations
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from urllib.parse import urlencode, urlsplit

# Avoid benchmarks/http.py shadowing the standard library.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection

from hug import _native

HUG = Path(sysconfig.get_path("scripts")) / "hug"
QUOTE = """def quote(weight: float, international: bool = False) -> float:
    return weight * (4.50 if international else 1.25)
"""
APP = 'import hug\n\n@hug.post("/quote")\n' + QUOTE
COMPONENT = (
    "import hug\n\n"
    + QUOTE
    + """

def rates():
    return [{"region": "International", "per_kg": 4.5}]

@hug.page("/quote")
def shipping():
    return hug.column(hug.form(quote), hug.table(rates, columns=["region", "per_kg"]))
"""
)
CASES = (
    (b'{"weight":10,"international":true}', b"45.0"),
    (b'{"weight":20,"international":true}', b"90.0"),
)
COMMANDS = {
    "dev": ["dev", "app.py"],
    "web": ["ui", "--web", "--no-open", "app.py"],
    "profile": ["profile", "app.py"],
    "export": ["profile", "app.py", "--export", "samples.jsonl"],
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprints(app=APP):
    extension = Path(_native.__file__).resolve()
    package = extension.parent
    files = {
        path.relative_to(package).as_posix(): digest(path)
        for path in sorted(package.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }
    direct = metadata.distribution("hug").read_text("direct_url.json")
    archive = json.loads(direct or "{}").get("archive_info", {})
    return {
        "wheel": archive.get("hashes", {}).get("sha256"),
        "binary": digest(HUG),
        "extension": digest(extension),
        "installed_files": files,
        "package_manifest": hashlib.sha256(
            json.dumps(files, sort_keys=True).encode()
        ).hexdigest(),
        "fixture": hashlib.sha256(app.encode()).hexdigest(),
        "driver": digest(__file__),
    }


def environment(modes=()):
    """Capture host details. Only include profile commands a caller selects."""

    def read(name):
        try:
            return Path(name).read_text().strip()
        except OSError:
            return ""

    cpu = next(
        (
            line.split(":", 1)[1].strip()
            for line in read("/proc/cpuinfo").splitlines()
            if line.startswith("model name")
        ),
        platform.processor(),
    )
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "hug": metadata.version("hug"),
        "protocol": _native.PROTOCOL,
        "cpu": cpu,
        "logical_cpus": os.cpu_count(),
        "affinity": sorted(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else None,
        "cpu_max": read("/sys/fs/cgroup/cpu.max") or None,
        "memory_max": read("/sys/fs/cgroup/memory.max") or None,
        "commands": {mode: ["hug", *COMMANDS[mode]] for mode in modes},
    }


def measure(host, warmup, samples):
    conn = HTTPConnection(host, timeout=5)
    try:
        conn.connect()
        sock = conn.sock
        latencies = []
        headers = {"Content-Type": "application/json"}
        for i in range(warmup + samples):
            payload, expected = CASES[i % len(CASES)]
            start = perf_counter_ns()
            conn.request("POST", "/quote", payload, headers)
            with conn.getresponse() as response:
                body = response.read()
                elapsed = perf_counter_ns() - start
                if (
                    response.status != 200
                    or response.getheader("Content-Type") != "application/json"
                    or body != expected
                    or conn.sock is not sock
                ):
                    raise RuntimeError(
                        f"Invalid response or lost connection at request {i + 1}"
                    )
            if i >= warmup:
                latencies.append(elapsed)
        return latencies
    finally:
        conn.close()


def measure_component(host, warmup, samples, path):
    """One form submission through its receipt, including a fresh table read."""
    conn = HTTPConnection(host, timeout=5)
    try:
        conn.request("GET", path)
        sock = conn.sock
        with conn.getresponse() as response:
            page = response.read()
            if (
                response.status != 200
                or not sock
                or b'data-hug-form="quote"' not in page
            ):
                raise RuntimeError("Missing initial form")
            cookie = response.getheader("Set-Cookie").split(";")[0]
            token = re.search(rb'name="_hug_csrf" value="([^"]+)"', page)[1]
        headers = {"Cookie": cookie}
        form_headers = {**headers, "Content-Type": "application/x-www-form-urlencoded"}
        cases = [
            (
                urlencode(
                    {
                        "_hug_csrf": token,
                        "_hug_form": "quote",
                        "weight": weight,
                        "international": "true",
                    }
                ),
                expected,
            )
            for weight, expected in ((10, b"<pre>45.0</pre>"), (20, b"<pre>90.0</pre>"))
        ]
        latencies = []
        for i in range(warmup + samples):
            payload, expected = cases[i % 2]
            start = perf_counter_ns()
            conn.request("POST", path, payload, form_headers)
            with conn.getresponse() as redirect:
                redirect.read()
                if redirect.status != 303 or redirect.getheader("Location") != path:
                    raise RuntimeError("Missing quote redirect")
            conn.request("GET", path, headers=headers)
            with conn.getresponse() as receipt:
                body = receipt.read()
                elapsed = perf_counter_ns() - start
                if (
                    receipt.status != 200
                    or receipt.headers.get_content_type() != "text/html"
                    or expected not in body
                    or b"<td>International</td><td>4.5</td>" not in body
                    or conn.sock is not sock
                ):
                    raise RuntimeError(
                        f"Invalid receipt or lost socket at submission {i + 1}"
                    )
            if i >= warmup:
                latencies.append(elapsed)
        return latencies
    finally:
        conn.close()


def verify_log(mode, log, count, component, path):
    if mode in ("dev", "web"):
        if "hug profile" in log:
            raise RuntimeError("Profiling unexpectedly enabled in control")
        return []
    common = ("total", "routing", "admission")
    stages = (
        {
            "GET": ("page", "render", "document", "table_read"),
            "POST": ("page", "form_binding", "form_success"),
        }
        if component
        else {"POST": ("binding", "callback", "serialization")}
    )
    reports = [
        line
        for line in log.splitlines()
        if re.match(rf"hug profile (GET|POST) {path} requests=", line)
    ]
    for method, names in stages.items():
        rows = [line for line in reports if line.startswith(f"hug profile {method} ")]
        total = count + int(method == "GET")  # initial form
        expected = [1 << i for i in range(total.bit_length())]
        if expected[-1] != total:
            expected.append(total)
        if len(rows) != len(expected):
            raise RuntimeError("Missing or duplicate profile reports")
        for line, n in zip(rows, expected, strict=True):
            if f" requests={n} refused=0 " not in line or any(
                f" {stage}[n={n} " not in line for stage in (*common, *names)
            ):
                raise RuntimeError(f"Unexpected {method} counters at request {n}")
    return reports


def trial(root, mode, args):
    # A real file accepts every diagnostic without pipe backpressure or a
    # reader thread on the timed client's interpreter.
    path = "/" if args.fixed else "/quote"
    command = [HUG, *COMMANDS[mode]]
    if args.worker_cpus:
        command = ["taskset", "-c", args.worker_cpus, *command]
    with tempfile.TemporaryFile() as diagnostics:
        proc = subprocess.Popen(
            command,
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=diagnostics,
            start_new_session=True,
        )
        try:
            if not select.select([proc.stdout], [], [], 15)[0]:
                raise RuntimeError(f"{mode} startup timed out")
            url = proc.stdout.readline().decode().strip()
            if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/", url):
                raise RuntimeError(f"{mode} did not announce a loopback address")
            host = urlsplit(url).netloc
            if args.component:
                latencies = measure_component(host, args.warmup, args.samples, path)
            else:
                latencies = measure(host, args.warmup, args.samples)
        finally:
            proc.send_signal(signal.SIGINT)
            try:
                rest, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                raise
        if proc.returncode or rest:
            raise RuntimeError(f"{mode} exited abnormally or reloaded")
        diagnostics.seek(0)
        log = diagnostics.read()
    reports = verify_log(
        mode, log.decode(), args.warmup + args.samples, args.component, path
    )
    if mode == "export":
        target = root / "samples.jsonl"
        rows = [json.loads(line) for line in target.read_text().splitlines()]
        target.unlink()
        if len(rows) != len(reports):
            raise RuntimeError("Lost export snapshots")
        for row, line in zip(rows, reports, strict=True):
            if (
                row["route"] != path
                or not line.startswith(f"hug profile {row['method']} {path} ")
                or f" requests={row['requests']} " not in line
                or row["refused"]
                or {k: v["n"] for k, v in row["stages"].items()}
                != {key: int(n) for key, n in re.findall(r" (\w+)\[n=(\d+) ", line)}
            ):
                raise RuntimeError("Invalid export snapshot")
    ordered = sorted(latencies)
    return {
        "mode": mode,
        "latencies_ns": latencies,
        "latency_ns": {
            f"p{p}": ordered[math.ceil(args.samples * p / 100) - 1]
            for p in (50, 95, 99)
            if args.samples >= 100 / (100 - p)
        },
        "reports": reports,
        "stderr_bytes": len(log),
    }


def pair(root, number, args, modes):
    orders = list(permutations(modes))
    order = orders[(number - 1) % len(orders)]
    control = modes[0]
    load = os.getloadavg()
    runs = [trial(root, mode, args) for mode in order]
    values = {run["mode"]: run["latency_ns"] for run in runs}
    return {
        "pair": number,
        **(
            {
                "export_delta_ns": {
                    p: values["export"][p] - v for p, v in values["profile"].items()
                }
            }
            if args.export
            else {}
        ),
        "loadavg_before": load,
        "runs": runs,
        "delta_ns": {p: values["profile"][p] - v for p, v in values[control].items()},
        "delta_percent": {
            p: 100 * (values["profile"][p] / v - 1) for p, v in values[control].items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export",
        action="store_true",
        help="Include JSONL export in balanced groups of six",
    )
    parser.add_argument(
        "--worker-cpus", help="Linux taskset CPU list for each server process"
    )
    parser.add_argument(
        "--component",
        action="store_true",
        help="Submit a form and follow its receipt with a rates table",
    )
    parser.add_argument(
        "--fixed",
        action="store_true",
        help="With --component, compare a single root page against hug ui --web without reload",
    )
    parser.add_argument("--pairs", type=int, default=12)
    parser.add_argument("--samples", type=int, default=5000)
    parser.add_argument("--warmup", type=int, default=1024)
    args = parser.parse_args()
    if os.name != "posix" or args.pairs < 1 or args.samples < 2 or args.warmup < 1:
        parser.error("Use POSIX, at least one pair, one warmup and two samples")
    if args.fixed and not args.component:
        parser.error("--fixed requires --component")
    app = COMPONENT if args.component else APP
    if args.fixed:
        app = app.replace('@hug.page("/quote")', '@hug.page("/")')
    modes = ["web" if args.fixed else "dev", "profile"]
    if args.export:
        if args.pairs % 6:
            parser.error("Use a multiple of six pairs with --export")
        modes.append("export")
    before = fingerprints(app)
    env = environment(modes)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "app.py").write_bytes(app.encode())
        pairs = [pair(root, i + 1, args, modes) for i in range(args.pairs)]
    if before != fingerprints(app):
        raise RuntimeError("Build or driver changed during benchmark")
    summary = {
        metric: {p: median(row[metric][p] for row in pairs) for p in pairs[0][metric]}
        for metric in (
            ("delta_ns", "delta_percent", "export_delta_ns")
            if args.export
            else ("delta_ns", "delta_percent")
        )
    }
    print(
        json.dumps(
            {
                "environment": env,
                "sha256": before,
                "options": vars(args),
                "median_paired": summary,
                "pairs": pairs,
            }
        )
    )


if __name__ == "__main__":
    main()
