"""Exercise opt-in SQLite admission on the actual protected HTML board."""

import argparse
import asyncio
import gzip
import inspect
import itertools
import json
import math
import runpy
import shutil
import sqlite3
import sys
import tempfile
import threading
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from time import perf_counter_ns as now
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = runpy.run_path(str(HERE / "board_overlap.py"))
HTML, WRITES, BOARD = (BASE[name] for name in ("HTML", "WRITES", "BOARD"))
ORACLE = WRITES["ORACLE"]
MESSAGE = "The board is busy. Your message was not saved. Please submit it again later."
RATE = 120


class Admission:
    def __init__(self, database, capacity):
        self.database = database.resolve()
        self.capacity = capacity
        self.condition = threading.Condition()
        self.pending = []

    @contextmanager
    def slot(self, entered):
        if not self.capacity:
            entered()
            yield True
            return
        token = object()
        with self.condition:
            accepted = len(self.pending) < self.capacity
            if accepted:
                self.pending.append(token)
                try:
                    entered()
                    self.condition.wait_for(lambda: self.pending[0] is token)
                except BaseException:
                    self.pending.remove(token)
                    self.condition.notify_all()
                    raise
        if not accepted:
            yield False
            return
        try:
            yield True
        finally:
            with self.condition:
                self.pending.pop(0)
                self.condition.notify_all()


WORKER = """
from contextvars import ContextVar
from typing import Annotated
from time import perf_counter_ns as now
import json
import sqlite3

gate = Admission(Path("board.sqlite3"), capacity)
trace = []
marker = ContextVar("marker")

@hug.lifespan
def _lifetime():
    db = sqlite3.connect(gate.database)
    assert db.execute("PRAGMA synchronous").fetchone() == (2,)
    assert db.execute("PRAGMA journal_mode").fetchone() == (journal,)
    if idle:
        db.execute("SELECT count(*) FROM hug_records").fetchall()
    else:
        db.close()
    yield
    start = now()
    if idle:
        db.close()
    Path("report.json").write_text(json.dumps([now() - start if idle else 0, trace]))

def create_post(email: Annotated[str, hug.Email()], text: Annotated[str, hug.NonEmpty()], *, _actor):
    ticket = int(email.removeprefix("writer-s").partition("@")[0])
    record = {"ticket": ticket, "entry": now()}
    def entered():
        record["queued"] = now()
        if rehearsal:
            Path(f"queued-{ticket}").touch()
    owner = (_actor, threading.get_ident())
    token = marker.set(owner)
    try:
        with gate.slot(entered) as accepted:
            if not accepted:
                record["status"] = "busy"
                raise hug.InputError("text", busy_message)
            record["turn"] = now()
            if marker.get() != (_actor, threading.get_ident()):
                raise RuntimeError("Lost callback context")
            if _actor not in json.loads(Path("members.json").read_text()).values():
                record["status"] = "denied"
                raise PermissionError
            _writer(email, text)
            record["end"] = now()
            record["status"] = "saved"
    finally:
        trace.append(record)
        marker.reset(token)
"""


def stage(root, capacity, mode, rehearsal=False):
    path = root / "board.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        journal = "delete" if mode == "default" else "wal"
        if db.execute(f"PRAGMA journal_mode={journal}").fetchone() != (journal,):
            raise RuntimeError("Unexpected journal")
    app = root / "app.py"
    source = app.read_text().replace(
        "import create_post,", "import create_post as _writer,"
    )
    settings = {
        "capacity": capacity,
        "journal": journal,
        "idle": mode == "wal_idle",
        "rehearsal": rehearsal,
        "busy_message": MESSAGE,
    }
    app.write_text(
        source
        + "\nfrom pathlib import Path\nimport threading\nfrom contextlib import contextmanager\n"
        + inspect.getsource(Admission)
        + "".join(f"{key} = {value!r}\n" for key, value in settings.items())
        + WORKER
    )


def retained(body, fields, email, text):
    page = ORACLE["_parse"](body)
    return bool(
        page
        and page.full()
        and page.hidden == fields
        and page.public_table()
        and page.private_addresses == 1
        and not page.saved
        and page.inputs["email"].get("value") == email
        and page.inputs["text"].get("value") == text
        and page.inputs["text"].get("aria-invalid") == "true"
        and MESSAGE.encode() in body
    )


async def submit(client, origin, slot, ticket):
    headers, fields = slot
    email, text = WRITES["draft"](ticket, "seconds")
    async with client.post(
        origin,
        headers=dict(headers, Origin=origin[:-1]),
        data=dict(fields, email=email, text=text),
        allow_redirects=False,
    ) as response:
        body = await response.read()
        if response.status == 400 and retained(body, fields, email, text):
            return "busy"
        if (
            response.status == 403
            and email.encode() not in body
            and MESSAGE.encode() not in body
        ):
            return "denied"
        if response.status != 303 or response.headers.getall("Location", []) != ["/"]:
            raise RuntimeError(f"Unexpected form response {response.status}")
    async with client.get(origin, headers=headers, allow_redirects=False) as response:
        result = WRITES["check_feedback"](await response.read(), fields, email, text)
        if response.status != 200 or result != "ok":
            raise RuntimeError(f"Invalid confirmation {result}")
    return "saved"


async def rehearse(root, client, origin, slots, tokens):
    async def queued(ticket):
        async with asyncio.timeout(1):
            while not (root / f"queued-{ticket}").exists():
                await asyncio.sleep(0.005)

    with closing(sqlite3.connect(root / "board.sqlite3")) as lock:
        lock.execute("BEGIN IMMEDIATE")
        first = asyncio.create_task(submit(client, origin, slots[1], 0))
        await queued(0)
        second = asyncio.create_task(submit(client, origin, slots[0], 1))
        await queued(1)
        busy = await submit(client, origin, slots[3], 2)
        HTML["members"](root, tokens, revoke_first=True)
    saved, denied = await asyncio.gather(first, second)
    if (saved, denied, busy) != ("saved", "denied", "busy") or persisted(root, 3) != [
        0
    ]:
        raise RuntimeError("Wrong result during controlled contention")
    retry = await submit(client, origin, slots[3], 2)
    if retry != "saved" or persisted(root, 3) != [0, 2]:
        raise RuntimeError("Manual recovery failed")


def persisted(root, count):
    lookup = {WRITES["draft"](i, "seconds"): i for i in range(count)}
    return [lookup.get(post, -1) for post in WRITES["snapshot"](root).elements()]


async def workload(client, origin, slots, count):
    start = now()
    rows = []
    tickets = iter(range(count))

    async def caller(slot):
        for i in tickets:
            due = start + i * 10**9 // RATE
            if due > now():
                await asyncio.sleep((due - now()) / 1e9)
            sent = now()
            status = await submit(client, origin, slot, i)
            rows.append([i, sent - due, now() - due, status])

    await asyncio.gather(*(caller(slot) for slot in slots))
    return sorted(rows)


def summarize(rows, trace, commits, capacity):
    if [r[0] for r in rows] != list(range(len(rows))) or not rows:
        raise ValueError("Wrong tickets")
    if Counter((r[0], r[3]) for r in rows) != Counter(
        (t["ticket"], t["status"]) for t in trace
    ):
        raise ValueError("Worker disagrees with responses")
    saved = [r for r in rows if r[3] == "saved"]
    busy = [r for r in rows if r[3] == "busy"]
    if (
        len(saved) + len(busy) != len(rows)
        or not saved
        or sorted(commits) != [r[0] for r in saved]
    ):
        raise ValueError("Wrong post set")
    accepted = [t for t in trace if t["status"] == "saved"]
    if capacity:
        ordered = sorted(accepted, key=lambda t: t["queued"])
        if [t["ticket"] for t in ordered] != commits or any(
            a["end"] > b["turn"] for a, b in itertools.pairwise(ordered)
        ):
            raise ValueError("Unfair admission")
    if any("turn" in t for t in trace if t["status"] == "busy"):
        raise ValueError("Refused call entered writer")

    def p95(values):
        return (
            sorted(values)[math.ceil(len(values) * 0.95) - 1] / 1e6 if values else None
        )

    return {
        "saved": len(saved),
        "busy": len(busy),
        "saved_p95_ms": p95([r[2] for r in saved]),
        "busy_p95_ms": p95([r[2] for r in busy]),
        "dispatch_p95_ms": p95([r[1] for r in rows]),
        "busy_response_p95_ms": p95([r[2] - r[1] for r in busy]),
        "saved_response_p95_ms": p95([r[2] - r[1] for r in saved]),
        "queue_p95_ms": p95([t["turn"] - t["queued"] for t in accepted]),
    }


async def trial(root, tokens, mode, capacity, cpus, count):
    rehearsal = count == 0
    HTML["members"](root, tokens)
    stage(root, capacity, mode, rehearsal)
    args = SimpleNamespace(server_cpus=cpus, connections=8)
    async with BOARD["server"]("hug", root, args, HTML["BINARY"], html=True) as (
        client,
        origin,
        _,
    ):
        slots = [await WRITES["login"](client, origin, tokens[i % 2]) for i in range(8)]
        if rehearsal:
            await rehearse(root, client, origin, slots, tokens)
        else:
            rows = await workload(client, origin, slots, count)
    close, trace = json.loads((root / "report.json").read_text())
    if rehearsal:
        if persisted(root, 3) != [0, 2] or Counter(
            t["status"] for t in trace
        ) != Counter(saved=2, denied=1, busy=1):
            raise RuntimeError("Wrong rehearsal outcomes after shutdown")
        return {
            "mode": mode,
            "commits": persisted(root, 3),
            "outcomes": sorted((t["ticket"], t["status"]) for t in trace),
        }
    zero = min(t["entry"] for t in trace)
    for t in trace:
        for key in t.keys() - {"ticket", "status"}:
            t[key] -= zero
    commits = persisted(root, count)
    return {
        "mode": mode,
        "capacity": capacity,
        "idle_close_ns": close,
        "trace": trace,
        "rows": rows,
        "commits": commits,
        "summary": summarize(rows, trace, commits, capacity),
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--server-cpus", type=int, nargs="+", required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or args.output.exists() or not args.directory.is_dir():
        parser.error("Use python -I with a scratch directory and new output")
    metadata = BASE["provenance"](args.wheel)
    metadata["server_cpus"] = args.server_cpus
    metadata["sources"]["benchmarks/board_admission.py"] = BASE["digest"](
        Path(__file__)
    )
    metadata["rate"] = RATE
    cpu = runpy.run_path(str(HERE / "storage_commit.py"))["cpu"]
    runs = []
    rehearsals = []
    with tempfile.TemporaryDirectory(dir=args.directory) as tmp:
        seed = Path(tmp).resolve() / "seed"
        tokens = HTML["stage"](seed, "hug")[:2]

        async def launch(mode, capacity, count):
            with tempfile.TemporaryDirectory(dir=tmp) as folder:
                root = shutil.copytree(seed, Path(folder).resolve() / "board")
                return await trial(
                    root, tokens, mode, capacity, args.server_cpus, count
                )

        for mode in ("default", "wal_idle"):
            rehearsals.append(await launch(mode, 2, 0))
            print("Rehearsed", mode, flush=True)
        cases = [
            ("default", 0),
            ("default", 4),
            ("wal", 0),
            ("wal", 4),
            ("wal_idle", 4),
            ("wal_idle", 0),
        ]
        for repeat in range(1 if args.smoke else 3):
            offset = repeat * 2
            order = cases[offset:] + cases[:offset]
            for mode, cap in reversed(order) if repeat % 2 else order:
                before, idle = cpu()
                run = await launch(mode, cap, 16 if args.smoke else 128)
                after, resting = cpu()
                run["cpu_busy"] = 1 - (resting - idle) / (after - before)
                print(mode, cap, run["summary"], flush=True)
                runs.append(run)
    with args.output.open("xb") as output:
        output.write(
            gzip.compress(
                json.dumps(
                    {"metadata": metadata, "runs": runs, "rehearsals": rehearsals},
                    separators=(",", ":"),
                ).encode(),
                mtime=0,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
