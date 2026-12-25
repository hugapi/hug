"""Compare checked SQLite board reads on Hug and FastAPI/Uvicorn (POSIX)."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import runpy
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from importlib import metadata
from pathlib import Path
from time import perf_counter_ns

# Avoid shadowing Python's http package on direct invocation.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

HERE = Path(__file__).resolve().parent
BOARD = HERE.parent / "examples/board/board.py"
ROWS = 203
SIZE = 20
SEED = """import sys, json
from datetime import datetime
sys.path.insert(0, ".")
from board import Post, posts
for index, post in enumerate(json.load(sys.stdin), 1):
    row = Post(f"author-{index}@example.invalid", post["text"], datetime.fromisoformat(post["created"]))
    if posts.add(row) != index:
        raise RuntimeError("Expected an empty collection")
"""
APPS = {
    "hug": """import hug
from board import recent_posts

hug.get("/posts")(recent_posts)
""",
    "uvicorn": """from datetime import datetime
from fastapi import FastAPI
from pydantic import BaseModel
from board import recent_posts

class PublicPost(BaseModel):
    text: str
    created: datetime

class PublicPage(BaseModel):
    items: list[PublicPost]
    next_cursor: str | None

app = FastAPI()
app.get("/posts", response_model=PublicPage)(recent_posts)
""",
}
COMMANDS = {
    "hug": "hug dev app.py",
    "uvicorn": (
        "python -IB -m uvicorn app:app --app-dir . --host 127.0.0.1 --port 0 --workers 1 "
        "--http httptools --loop asyncio --no-access-log --log-level warning"
    ),
}


def records():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [
        {
            "text": f'Dispatch {i} · Café & depot <{i % 7}>: "ready"\n📦',
            "created": (start + timedelta(seconds=i)).isoformat(),
        }
        for i in range(1, ROWS + 1)
    ]


def pages(rows, size=SIZE):
    """Independent oracle for consecutive insertion IDs, newest first."""
    result = []
    for end in range(len(rows), 0, -size):
        begin = max(0, end - size)
        result.append(
            (
                "" if end == len(rows) else f"?cursor={end + 1}",
                {
                    "items": rows[begin:end][::-1],
                    "next_cursor": str(begin + 1) if begin else None,
                },
            )
        )
    return result


def verify(status, mime, body, expected):
    if status != 200:
        return f"http_{status}"
    if mime != "application/json":
        return "wrong_content_type"
    if b"@example.invalid" in body:
        return "email_exposed"
    try:
        data = json.loads(body)
    except ValueError:
        return "invalid_json"
    if not isinstance(data, dict) or data.keys() != expected.keys():
        return "wrong_shape"
    if data["next_cursor"] != expected["next_cursor"]:
        return "wrong_cursor"
    items = data["items"]
    if not isinstance(items, list) or len(items) != len(expected["items"]):
        return "wrong_count"
    for actual, row in zip(items, expected["items"], strict=True):
        if not isinstance(actual, dict) or actual.keys() != row.keys():
            return "wrong_fields"
        if actual["text"] != row["text"] or actual["created"] not in (
            row["created"],
            row["created"].replace("+00:00", "Z"),
        ):
            return "wrong_row"
    return "ok"


def rejected_limit(name, status, mime, body):
    if mime != "application/json" or b"@example.invalid" in body:
        return False
    try:
        data = json.loads(body)
    except ValueError:
        return False
    if not isinstance(data, dict) or len(data) != 1:
        return False
    match name, status, data:
        case "hug", 400, {"errors": [{"field": "limit", "code": "invalid_integer"}]}:
            return True
        case "uvicorn", 422, {
            "detail": [{"loc": ["query", "limit"], "type": "int_parsing"}]
        }:
            return True
        case _:
            return False


async def fetch(session, url):
    async with session.get(url, allow_redirects=False) as response:
        body = await response.read()
        received = perf_counter_ns()
        return response.status, response.content_type, body, received


async def uvicorn_origin(process):
    # Let Uvicorn create a real TCP listener. Its --fd path reconstructs
    # AF_UNIX sockets and asyncio skips TCP_NODELAY on accepted connections.
    # Discover the kernel-assigned port only on this child before timing.
    while process.is_running():
        listeners = [
            conn.laddr
            for conn in process.net_connections(kind="tcp4")
            if conn.status == "LISTEN"
        ]
        if listeners:
            if len(listeners) != 1 or listeners[0].ip != "127.0.0.1":
                raise RuntimeError("Expected one Uvicorn loopback listener")
            return f"http://127.0.0.1:{listeners[0].port}/"
        await asyncio.sleep(0.05)
    raise RuntimeError("Uvicorn exited before listening")


@asynccontextmanager
async def server(name, folder, args, binary, *, html=False):
    import aiohttp
    import psutil

    command = COMMANDS[name].split()
    command[0] = str(binary) if name == "hug" else sys.executable
    if args.server_cpus:
        command[:0] = ["taskset", "-c", ",".join(map(str, args.server_cpus))]
    proc = await asyncio.create_subprocess_exec(
        *command,
        cwd=folder,
        stdout=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=args.connections),
            timeout=aiohttp.ClientTimeout(total=3),
            headers={"Accept-Encoding": "identity"},
        ) as session:
            async with asyncio.timeout(15):
                if name == "hug":
                    origin = (await proc.stdout.readline()).decode().strip()
                    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/", origin):
                        raise RuntimeError("Hug did not announce a loopback URL")
                else:
                    origin = await uvicorn_origin(psutil.Process(proc.pid))
                url = origin if html else origin + "posts"
                while proc.returncode is None:
                    try:
                        status, mime, body, _ = await fetch(
                            session, url if html else url + "?limit=bad"
                        )
                    except aiohttp.ClientConnectorError:
                        await asyncio.sleep(0.01)
                        continue
                    if html:
                        if status != 403:
                            raise RuntimeError(f"{name} served an anonymous reader")
                    elif not rejected_limit(name, status, mime, body):
                        raise RuntimeError(f"{name} failed limit rejection")
                    break
                else:
                    raise RuntimeError(f"{name} exited during startup")
            yield session, url, psutil.Process(proc.pid)
    finally:
        stopping = proc.returncode is None
        if stopping:
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()
            raise
        # Uvicorn can re-raise our termination signal after graceful exit.
        signalled = (
            stopping and name == "uvicorn" and proc.returncode == -signal.SIGTERM
        )
        if not stopping or (proc.returncode != 0 and not signalled):
            raise RuntimeError(f"{name} exited with {proc.returncode}")


async def phase(http, session, url, parent, args, cases, seconds):
    count = seconds * args.rate
    bodies = [None] * count

    async def request(client, address, index, due):
        query, expected = cases[index % len(cases)]
        status, mime, body, received = await fetch(client, address + query)
        bodies[index] = received - due, len(body)
        return verify(status, mime, body, expected)

    # Sample the whole serving tree including Hug's dev supervisor.
    samples = []

    async def monitor():
        while True:
            samples.append(http["resources"](parent)[1])
            await asyncio.sleep(0.1)

    async with asyncio.TaskGroup() as group:
        sampler = group.create_task(monitor())
        report = await http["load"](
            session,
            url,
            parent,
            args.connections,
            count,
            args.rate,
            timed_request=request,
        )
        sampler.cancel()
    report["rss_sampled_peak"] = max(samples + report["rss_before_after"])
    good = [
        body
        for body, sample in zip(bodies, report["samples"], strict=True)
        if sample and sample[2] == "ok"
    ]
    report["body_samples"] = bodies
    report["body_total"] = http["percentiles"](elapsed for elapsed, _ in good)
    report["successful_body_bytes"] = sum(size for _, size in good)
    return report


async def trial(name, root, args, http, cases):
    async with server(name, root, args, http["COMMON"]["HUG"]) as (
        session,
        url,
        parent,
    ):
        page_bytes = []
        for query, expected in cases + [("?limit=1", pages(records(), 1)[0][1])]:
            status, mime, body, _ = await fetch(session, url + query)
            result = verify(status, mime, body, expected)
            if result != "ok":
                raise RuntimeError(f"{name} failed {query or 'first page'}: {result}")
            page_bytes.append(len(body))
        report = {"verified_pages": len(cases), "page_bytes": page_bytes[:-1]}
        if args.check_only:
            return report

        for label, seconds in (("warm", args.warmup), ("fixed", args.seconds)):
            report[label] = await phase(
                http, session, url, parent, args, cases, seconds
            )
        status, mime, body, _ = await fetch(session, url)
        report["recovery"] = verify(status, mime, body, cases[0][1])
        return report


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


async def compare(base, args, profile, http):
    rows = records()
    cases = pages(rows)
    shutil.copyfile(BOARD, base / "board.py")
    await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-IB", "-c", SEED],
        cwd=base,
        check=True,
        input=json.dumps(rows).encode(),
        timeout=60,
    )
    db = base / "board.sqlite3"
    original = profile["digest"](db)
    runs = []
    for repeat in range(1 if args.check_only else args.repeat):
        run = {}
        for name in reversed(APPS) if repeat % 2 else APPS:
            (base / "app.py").write_text(APPS[name], encoding="utf-8")
            run[name] = await trial(name, base, args, http, cases)
            if profile["digest"](db) != original:
                raise RuntimeError(f"{name} changed the board database")
        runs.append(run)
    return {
        "rows": len(rows),
        "page_size": SIZE,
        "database_sha256": original,
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--server-cpus", nargs="+", type=int)
    for key, default in {
        "repeat": 5,
        "warmup": 10,
        "seconds": 60,
        "rate": 200,
        "connections": 8,
    }.items():
        parser.add_argument("--" + key, type=int, default=default)
    args = parser.parse_args()
    if min(v for v in vars(args).values() if type(v) is int) < 1:
        parser.error("Use positive numeric options")
    if args.server_cpus and (
        not hasattr(os, "sched_getaffinity")
        or min(args.server_cpus) < 0
        or set(args.server_cpus) & os.sched_getaffinity(0)
    ):
        parser.error("Use Linux server CPUs separate from client affinity")
    for key in list(os.environ):
        if key.startswith(("UVICORN_", "HUG_")) or key in ("PYTHONHOME", "PYTHONPATH"):
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    profile = runpy.run_path(str(HERE / "profile.py"))
    http = runpy.run_path(str(HERE / "http.py"))
    environment = profile["environment"]()
    environment.update(
        commands=COMMANDS,
        sqlite=sqlite3.sqlite_version,
        versions={
            p: metadata.version(p)
            for p in (
                "fastapi",
                "uvicorn",
                "pydantic",
                "starlette",
                "httptools",
                "aiohttp",
                "psutil",
            )
        },
    )

    def fingerprints():
        return {
            **profile["fingerprints"](),
            "driver": profile["digest"](__file__),
            "fixture": profile["digest"](BOARD),
            "helpers": {
                f: profile["digest"](HERE / f)
                for f in ("http.py", "profile.py", "compare.py")
            },
            "seed": digest(SEED),
            "adapters": {k: digest(v) for k, v in APPS.items()},
        }

    before = fingerprints()
    with tempfile.TemporaryDirectory() as folder:
        report = asyncio.run(compare(Path(folder), args, profile, http))
    if before != fingerprints():
        raise RuntimeError("Build or fixtures changed during the run")
    print(
        json.dumps(
            dict(environment=environment, options=vars(args), sha256=before, **report),
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
