"""Compare identical installed wheels on loopback with one isolated store edit."""

import argparse
import gzip
import hashlib
import json
import os
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
from time import perf_counter_ns as now
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SOURCE = "798efc46a13ed36ea81ffd89dd4f68cb3f9f2c3b2d91512ee26e085947d0888c"
BURSTS = 3
WIDTH = 16
READS = 40
STEP_NS = 25_000_000
PROFILE = ["profile", "app.py", "--export", "profile.jsonl"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def treatment(source):
    if digest(source) != SOURCE:
        raise ValueError("Review the SQLite source before reusing this experiment")
    text = source.decode().replace(
        "from threading import Lock",
        "from threading import Lock\nfrom time import monotonic_ns",
    )
    text = text.replace(
        "        self._path = Path(path).resolve()",
        """        self._path = Path(path).resolve()
        self._owner = os.getpid()
        self._writer = Lock()""",
    )
    text = text.replace(
        """        import sqlite3

        with closing(sqlite3.connect(self._path)) as db, db:""",
        """        if self._owner != os.getpid():
            return self._write(name, schema, payload, None)
        started = None
        acquired = self._writer.acquire(blocking=False)
        if not acquired:
            started = monotonic_ns()
            acquired = self._writer.acquire(timeout=0.25)
        try:
            return self._write(name, schema, payload, started)
        finally:
            if acquired:
                self._writer.release()

    def _write(self, name, schema, payload, started):
        import sqlite3

        with closing(sqlite3.connect(self._path)) as db, db:""",
    )
    text = text.replace(
        '            db.execute("BEGIN IMMEDIATE")',
        """            if started is not None:
                remaining = max(0, 5_000_000_000 - (monotonic_ns() - started))
                db.execute(f"PRAGMA busy_timeout={remaining // 1_000_000}")
            db.execute("BEGIN IMMEDIATE")
            if started is not None:
                db.execute("PRAGMA busy_timeout=5000")""",
    )
    return text.encode()


def install(root, wheel, changed):
    subprocess.run([sys.executable, "-Im", "venv", root], check=True)
    python = root / "bin/python"
    subprocess.run(
        [
            python,
            "-Im",
            "pip",
            "--isolated",
            "install",
            "--quiet",
            "--no-index",
            "--no-cache-dir",
            "--no-deps",
            "--no-compile",
            wheel,
        ],
        check=True,
    )
    package = next(root.glob("lib/python*/site-packages/hug"))
    with zipfile.ZipFile(wheel) as bundle:
        for name in bundle.namelist():
            if name.endswith(".data/scripts/hug"):
                installed = root / "bin/hug"
            elif name.startswith("hug/") and not name.endswith("/"):
                installed = package.parent / name
            else:
                continue
            if installed.read_bytes() != bundle.read(name):
                raise ValueError("Installation differs from wheel")
    if changed:
        target = package / "store.py"
        if not target.resolve().is_relative_to(root) or target.stat().st_nlink != 1:
            raise ValueError("Need a private installation")
        target.write_bytes(treatment(target.read_bytes()))
    return python


def fixture(load, persistent):
    source = persistent(load["APP"])
    source = source.replace(
        "        started.append(ticket)",
        """        if ticket in committed:
            return ticket
        started.append(ticket)""",
    )
    return (
        source
        + """
@hug.get("/recent")
def recent():
    return [row.ticket for row in records.recent(limit=100).items]
"""
    )


def confirm(conn, ticket):
    with conn.getresponse() as response:
        if (
            response.status != 200
            or response.read() != str(ticket).encode()
            or response.headers.get_content_type() != "application/json"
        ):
            raise RuntimeError("Wrong ticket confirmation")
    return now()


def single(load, port, ticket):
    start = now()
    with closing(HTTPConnection("127.0.0.1", port, timeout=8)) as conn:
        load["write"](conn, ticket)
        return confirm(conn, ticket) - start


def read(port, due):
    sent = now()
    with closing(HTTPConnection("127.0.0.1", port, timeout=8)) as conn:
        conn.request("GET", "/recent")
        with conn.getresponse() as response:
            body = response.read()
            received = now()
            result = json.loads(body)
            if response.headers.get_content_type() != "application/json":
                raise RuntimeError("Wrong read response type")
            if response.status == 503 and "did not start" in result["error"]:
                result = None
            elif response.status != 200 or not isinstance(result, list):
                raise RuntimeError("Wrong read outcome")
    return sent - due, received - due, result


def burst(load, pool, port, worker, listener, index):
    with ExitStack() as stack:
        gates = []
        replies = []
        for i in range(WIDTH):
            ticket = (index + 1) * WIDTH + i
            conn = stack.enter_context(
                closing(HTTPConnection("127.0.0.1", port, timeout=10))
            )
            issued = now()
            load["write"](conn, ticket, hold=True)
            gate = stack.enter_context(listener.accept()[0])
            gate.settimeout(5)
            if gate.recv(4, socket.MSG_WAITALL) != ticket.to_bytes(4):
                raise RuntimeError("Wrong held ticket")
            gates.append(gate)
            replies.append((ticket, issued, pool.submit(confirm, conn, ticket)))
        offered = load["phase"](
            pool, port, worker, SimpleNamespace(rate=150, clients=24), 1, number=index
        )
        if offered["errors"]:
            raise RuntimeError(offered["routes"])
        release = now()
        for gate in gates:
            gate.sendall(b"+")
        readers = []
        for i in range(READS):
            due = release + i * STEP_NS
            if (wait := due - now()) > 0:
                time.sleep(wait / 1e9)
            readers.append(pool.submit(read, port, due))
        writes = [
            [ticket, issued - release, f.result() - release]
            for ticket, issued, f in replies
        ]
        reads = [task.result() for task in readers]
    return {"overload": offered["samples"], "writes": writes, "reads": reads}


def run(root):
    if not sys.flags.isolated or any(root.iterdir()):
        raise ValueError("Expected an isolated worker and empty temporary folder")
    load = runpy.run_path(str(HERE / "overload.py"))
    persistent = runpy.run_path(str(HERE / "sustained.py"))
    app = fixture(load, persistent["persistent_fixture"]).encode()
    (root / "app.py").write_bytes(app)
    (root / "public").mkdir()
    (root / "public/site.css").write_bytes(load["CSS"])
    hashes = load["PROFILE"]["fingerprints"]()
    unmodified = hashes["installed_files"].copy()
    del unmodified["store.py"]
    with socket.socket() as listener, ThreadPoolExecutor(64) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        (root / "port").write_text(str(listener.getsockname()[1]))
        command = [load["PROFILE"]["HUG"], *PROFILE]
        with load["SUPERVISOR"](root, command=command, shutdown=signal.SIGINT) as (
            child,
            port,
        ):
            worker = load["audit"](port)["worker"]
            serial = [single(load, port, i) for i in range(WIDTH)]
            bursts = [
                burst(load, pool, port, worker, listener, i) for i in range(BURSTS)
            ]
            replay = single(load, port, WIDTH)
            latest = read(port, now())[2]
            audit = load["audit"](port)
            if worker != audit.pop("worker"):
                raise RuntimeError("Worker changed")
    if child.returncode or b"export " in (root / "err").read_bytes():
        raise RuntimeError("Unclean shutdown or incomplete telemetry")
    exports = [
        json.loads(line) for line in (root / "profile.jsonl").read_text().splitlines()
    ]
    counts = {row["route"]: row for row in exports}
    tickets = persistent["reopen"](root / "audit.sqlite3", WIDTH * (BURSTS + 1))
    result = {
        "fixture": digest(app),
        "binary": hashes["binary"],
        "package": hashes["package_manifest"],
        "unmodified": digest(json.dumps(unmodified, sort_keys=True).encode()),
        "wheel": hashes["wheel"],
        "store": hashes["installed_files"]["store.py"],
        "serial": serial,
        "bursts": bursts,
        "replay": replay,
        "latest": latest,
        "audit": audit,
        "storage": tickets,
        "routes": counts,
    }
    verify(result)
    (root / "checked.json").write_text(json.dumps(result))


def verify(result):
    issued = list(range(WIDTH * (BURSTS + 1)))
    actual = result["storage"]["tickets"]
    if (
        result["audit"] != {"started": issued, "committed": issued}
        or sorted(actual) != issued
        or result["latest"] != actual[::-1]
    ):
        raise ValueError("Wrong issued or persisted tickets")
    if len(result["serial"]) != WIDTH or len(result["bursts"]) != BURSTS:
        raise ValueError("Incomplete workload")
    refused = 0
    for i, b in enumerate(result["bursts"]):
        base = (i + 1) * WIDTH
        if [w[0] for w in b["writes"]] != issued[base : base + WIDTH]:
            raise ValueError("Wrong confirmations")
        if len(b["overload"]) != 150 or len(b["reads"]) != READS:
            raise ValueError("Missing requests")
        for j, (route, outcome, lag, elapsed) in enumerate(b["overload"]):
            if (
                route != ("quote", "asset", "write")[j % 3]
                or outcome != ("ok" if route == "asset" else "refusal")
                or not 0 <= lag <= elapsed
            ):
                raise ValueError("Incorrect overload outcome")
        for lag, total, items in b["reads"]:
            if not 0 <= lag <= total:
                raise ValueError("Invalid client timing")
            if items is None:
                refused += 1
            elif (
                not base <= len(items) <= base + WIDTH
                or items[::-1] != actual[: len(items)]
            ):
                raise ValueError("Read was not a committed prefix")
    expected = {
        "/audit": (2, 0),
        "/quote": (0, BURSTS * 50),
        "/write": (len(issued) + 1, BURSTS * 50),
        "/recent": (BURSTS * READS + 1 - refused, refused),
    }
    if (
        set(result["routes"]) != set(expected)
        or result["storage"]["journal"] != "delete"
    ):
        raise ValueError("Unexpected routes or journal")
    for name, (callbacks, failures) in expected.items():
        route = result["routes"][name]
        if (
            route["queue_expired"] > failures
            or route["queue_cancelled"]
            or (name == "/write" and route["peak"] != WIDTH)
        ):
            raise ValueError("Wrong queue accounting")
        if (
            route["requests"] != callbacks + failures
            or route["refused"] != failures
            or route["stages"].get("callback", {}).get("n", 0) != callbacks
            or any(
                route[k]
                for k in (
                    "active",
                    "queued",
                    "abandoned",
                    "deadlines",
                    "unknown_writes",
                )
            )
        ):
            raise ValueError(f"Incorrect profile for {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or args.output.exists() or not args.directory.is_dir():
        parser.error(
            "Use isolated Python, an existing scratch directory and a new output"
        )
    from sqlite3 import sqlite_version

    cpu = runpy.run_path(str(HERE / "storage_commit.py"))["cpu"]
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        envs = [
            install(Path(tmp).resolve() / str(i), args.wheel.resolve(), i)
            for i in range(2)
        ]
        for index in range(1 if args.smoke else 4):
            for variant in (1, 0) if index % 2 else (0, 1):
                with tempfile.TemporaryDirectory(dir=args.directory) as directory:
                    root = Path(directory).resolve()
                    before, idle = cpu()
                    subprocess.run(
                        [
                            envs[variant],
                            "-IB",
                            Path(__file__).resolve(),
                            "--worker",
                            root,
                        ],
                        check=True,
                        timeout=100,
                    )
                    result = json.loads((root / "checked.json").read_text())
                    after, resting = cpu()
                    result.update(
                        advisory=bool(variant),
                        cpu_busy=1 - (resting - idle) / (after - before),
                    )
                    runs.append(result)
                    print(
                        index,
                        variant,
                        [
                            round(max(w[2] for w in b["writes"]) / 1e6)
                            for b in result["bursts"]
                        ],
                        flush=True,
                    )
    if len({r["binary"] for r in runs}) != 1 or {r["wheel"] for r in runs} != {
        digest(args.wheel.read_bytes())
    }:
        raise RuntimeError("Unmatched worker binaries")
    for name in ("unmodified", "fixture"):
        if len({r[name] for r in runs}) != 1:
            raise ValueError("Unexpected application or package changes")
    with zipfile.ZipFile(args.wheel) as wheel:
        expected = [SOURCE, digest(treatment(wheel.read("hug/store.py")))]
    if any(r["store"] != expected[int(r["advisory"])] for r in runs):
        raise RuntimeError("Unmatched treatment")
    data = {
        "python": sys.version.split()[0],
        "sqlite": sqlite_version,
        "helpers": {
            p: digest((HERE / p).read_bytes())
            for p in (
                "overload.py",
                "sustained.py",
                "reload.py",
                "profile.py",
                "storage_commit.py",
            )
        },
        "runs": runs,
        "cpus": sorted(os.sched_getaffinity(0)),
        "driver": digest(Path(__file__).read_bytes()),
    }
    with args.output.open("xb") as output:
        output.write(
            gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
        )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        run(Path(sys.argv[2]))
    else:
        main()
