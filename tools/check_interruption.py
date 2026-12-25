"""Interrupt only disposable local Hug workers. No system services or public listeners."""

import html
import json
import os
import re
import runpy
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

PROXY = runpy.run_path(str(Path(__file__).with_name("check_proxy.py")))
BOARD = PROXY["PROJECT"] / "examples/board/board.py"
FIRST = ("ack@example.org", "<b>Acknowledged</b>")
BEFORE = ("before@example.org", "<b>Before commit</b>")
AFTER = ("after@example.org", "<b>After commit</b>")
FRESH = ("fresh@example.org", "<b>Fresh session</b>")
EMAILS = [email for email, _ in (FIRST, BEFORE, AFTER, FRESH)]


def application():
    source = BOARD.read_text(encoding="utf-8")
    write = "    posts.add(Post(email, text, datetime.now(UTC)))"
    if source.count(write) != 1:
        raise RuntimeError("Review the changed board fixture.")
    # Mark actual callback starts, independently of SQLite. Hold the second
    # interrupted request after the real store.add returns, before HTTP success.
    prefix = """import os
import time
from pathlib import Path
with Path("imports").open("a") as log:
    print(os.getpid(), file=log)
"""
    instrumented = f"""    with Path("calls").open("a") as log:
        print("started", file=log)
{write}
    if Path("pause").exists():
        Path("committed").touch()
        time.sleep(10)
"""
    return prefix + source.replace(write, instrumented)


def read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def check_rows(database, expected):
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        rows = [
            json.loads(payload)
            for (payload,) in db.execute(
                "SELECT payload FROM hug_records WHERE collection='posts' ORDER BY id"
            )
        ]
    assert [(row["_email"], row["text"]) for row in rows] == expected, (
        "Unexpected database contents"
    )


def board(request, expected):
    status, headers, body = request("/")
    assert status == 200
    assert all(email not in body for email in EMAILS)
    for item in [FIRST, BEFORE, AFTER, FRESH]:
        assert body.count(html.escape(item[1])) == expected.count(item)
    return PROXY["session"](headers, body)


def command(origin, uds):
    return [
        Path(sys.executable).parent / "hug",
        "start",
        "app.py",
        "--origin",
        origin,
        "--socket",
        uds,
    ]


def occupied(root, origin, uds, env):
    previous = uds.lstat()
    imports = read(root / "imports")
    denied = subprocess.run(
        command(origin, uds),
        cwd=root,
        env=env,
        capture_output=True,
        timeout=6,
        check=False,
    )
    assert denied.returncode == 2 and b"Cannot reserve --socket" in denied.stderr
    assert os.path.samestat(previous, uds.lstat())
    assert read(root / "imports") == imports, "Occupied socket must fail before import"


@contextmanager
def worker(root, origin, uds, label):
    env = dict(PROXY["environment"](root), HUG_PYTHON=sys.executable)
    log_path = root / f"{label}.log"
    with log_path.open("wb") as log:
        child = subprocess.Popen(
            command(origin, uds),
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
        )
    try:
        deadline = time.monotonic() + 8
        while "Ready for " not in read(log_path):
            if child.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError("Private worker failed to become ready.")
            time.sleep(0.01)
        assert int(read(root / "imports").splitlines()[-1]) == child.pid
        identity = uds.lstat()
        assert stat.S_ISSOCK(identity.st_mode) and not identity.st_mode & 0o077
        occupied(root, origin, uds, env)
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=4)
                raise
    if child.returncode == -signal.SIGKILL:
        # This socket belongs to our just-reaped child, inside our private
        # temporary directory. Never generalize this to arbitrary paths.
        occupied(root, origin, uds, env)
        assert os.path.samestat(identity, uds.lstat())
        uds.unlink()
    else:
        assert child.returncode == 0 and not uds.exists()


def submit(request, session, item):
    cookie, token = session
    return request(
        "/",
        {
            "_hug_form": "create_post",
            "_hug_csrf": token,
            "email": item[0],
            "text": item[1],
        },
        Cookie=cookie,
    )


def committing(database):
    if not database.with_suffix(".sqlite3-journal").is_file():
        return False
    # A second reader can coexist with a RESERVED writer. It becomes busy
    # once the writer is trying to obtain the exclusive commit lock.
    # SQLite can reuse this process's shared lock. Probe in another process.
    probe = """import sqlite3
db = sqlite3.connect("file:board.sqlite3?mode=ro", uri=True, timeout=0)
try:
    db.execute("SELECT count(*) FROM hug_records").fetchone()
except sqlite3.OperationalError as error:
    if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
        raise
    print("busy")
"""
    return (
        subprocess.check_output(
            [sys.executable, "-IB", "-c", probe], cwd=database.parent, timeout=2
        )
        == b"busy\n"
    )


def interrupt(request, session, item, child, ready):
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(submit, request, session, item)
        deadline = time.monotonic() + 3
        while not ready():
            if waiting.done() or time.monotonic() >= deadline:
                raise RuntimeError("Did not reach the selected commit boundary.")
            time.sleep(0.005)
        assert not waiting.done()
        child.kill()
        assert child.wait(timeout=3) == -signal.SIGKILL
        status, headers, body = waiting.result(timeout=5)
        assert status == 502 and "Location" not in headers
        assert not body.strip(), "Unexpected proxy error body"


def check_logs(root, sessions):
    gate = re.search(r"@trial header X-Hug-Trial (\w+)", read(root / "Caddyfile"))[1]
    sensitive = [*EMAILS, gate, "Traceback"]
    for cookie, token in sessions:
        sensitive.extend((cookie.split("=", 1)[1], token))
    for log in root.glob("*.log"):
        text = read(log)
        assert all(value not in text for value in sensitive), "Private data in logs"
    # Keep failure evidence even while removing all request headers.
    errors = []
    for line in read(root / "proxy.log").splitlines():
        if line.startswith("{"):
            entry = json.loads(line)
            if entry.get("status") == 502:
                errors.append(entry["request"])
    assert len(errors) == 2, "Expected both upstream errors in the proxy log"
    assert all(r["method"] == "POST" and "headers" not in r for r in errors)


def run():
    if not __debug__ or os.name != "posix" or not PROXY["CADDY"]:
        raise RuntimeError("Use Unix Python without -O and put Caddy on PATH.")
    with tempfile.TemporaryDirectory(dir=PROXY["ROOT"]) as tmp:
        root = Path(tmp)
        assert stat.S_IMODE(root.stat().st_mode) == 0o700
        uds = root / "web.sock"
        database = root / "board.sqlite3"
        calls = root / "calls"
        (root / "app.py").write_text(application(), encoding="utf-8")
        with PROXY["proxy"](root, uds) as (origin, request):
            with worker(root, origin, uds, "before") as child:
                first = board(request, [])
                assert submit(request, first, FIRST)[0] == 303
                before = board(request, [FIRST])
                with closing(sqlite3.connect(database)) as reader:
                    assert reader.execute("PRAGMA journal_mode").fetchone() == (
                        "delete",
                    )
                    reader.execute("BEGIN")
                    assert reader.execute(
                        "SELECT count(*) FROM hug_records"
                    ).fetchone() == (1,)
                    interrupt(
                        request, before, BEFORE, child, lambda: committing(database)
                    )
            check_rows(database, [FIRST])
            print(
                "Interrupted before commit: 502, acknowledged post intact, incomplete insert absent"
            )
            with worker(root, origin, uds, "after") as child:
                assert submit(request, before, BEFORE)[0] == 403
                after = board(request, [FIRST])
                (root / "pause").touch()

                def committed():
                    if not (root / "committed").exists():
                        return False
                    check_rows(database, [FIRST, AFTER])
                    return True

                interrupt(request, after, AFTER, child, committed)
            check_rows(database, [FIRST, AFTER])
            print("Interrupted after commit: 502, both committed posts intact")
            (root / "pause").unlink()
            with worker(root, origin, uds, "restart"):
                assert submit(request, after, AFTER)[0] == 403
                fresh = board(request, [FIRST, AFTER])
                assert read(calls).splitlines() == ["started"] * 3
                assert submit(request, fresh, FRESH)[0] == 303
                board(request, [FIRST, AFTER, FRESH])
            check_rows(database, [FIRST, AFTER, FRESH])
            assert read(calls).splitlines() == ["started"] * 4
        check_logs(root, [first, before, after, fresh])
        print(
            "Old forms refused, no automatic replay, new write confirmed and logs checked"
        )


if __name__ == "__main__":
    os.umask(0o077)
    run()
