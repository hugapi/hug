"""Observe disposable local document readers across one configured session budget."""

import argparse
import gzip
import json
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

from http.client import HTTPConnection

HERE = Path(__file__).resolve().parent
MONITOR = runpy.run_path(str(HERE / "reload_retention.py"))
EDITS = MONITOR["EDITS"]
COMMON = MONITOR["COMMON"]
CAP = 512


def validate(name, text, path="/"):
    if name == "table":
        expected = EDITS["MESSAGES"][::-1]
        expected = expected[:20] if path == "/" else expected[20:]
        if (
            re.findall(r"parcel-\d+", text) != expected
            or "reader@example.org" in text
            or "<form " in text
            or 'data-hug-table="recent_posts"' not in text
        ):
            raise RuntimeError("Unexpected reader result")
    elif name == "board":
        if EDITS["classify"](text, False) != "correct":
            raise RuntimeError("Missing board content or session")
    elif name == "display":
        if ">Hello<" not in text or "<form" in text:
            raise RuntimeError("Expected display-only page")
    elif not (
        "<h1>Notes from the inlet</h1>" in text
        and text.count("<article ") == 3
        and "The sound under the pier" in text
        and "The heron’s second try" in text
    ):
        raise RuntimeError("Missing journal content")


def read(port, name, cookie="", *, boundary=False):
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/", headers={"Cookie": cookie} if cookie else {})
        response = conn.getresponse()
        text = response.read().decode()
        issued = response.getheader("Set-Cookie", "").partition(";")[0]
        if boundary and response.status == 503 and not issued and not text:
            return 503, ""
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise RuntimeError(
                f"Unexpected document status or type ({response.status})"
            )
        validate(name, text)
        if name == "board" and not issued:
            raise RuntimeError("Missing board session")
        if cookie and issued != cookie:
            raise RuntimeError("Existing session replaced")
        return response.status, issued
    finally:
        conn.close()


def stage(root, name):
    if name in ("board", "table"):
        source = EDITS["BOARD"].read_text()
        if name == "table":
            source = source.partition("@hug.page")[0] + (
                '@hug.page("/")\ndef home():\n'
                '    return hug.table(recent_posts, columns=["created","text"], page_size=20, refresh_every=30)\n'
            )
        (root / "app.py").write_text(source)
        subprocess.run(
            [sys.executable, "-B", "-c", EDITS["SEED"]],
            cwd=root,
            check=True,
            timeout=15,
        )
        return EDITS["rows"](root)
    elif name == "display":
        (root / "app.py").write_text(
            'import hug\n@hug.page("/")\ndef home():\n    return hug.column(hug.text("Hello"))\n'
        )
    else:
        blog = HERE.parent / "examples/blog"
        shutil.copyfile(blog / "blog.py", root / "app.py")
        for folder in ("assets", "templates"):
            shutil.copytree(blog / folder, root / folder)


def payload(port, name, path="/", *, fragment=False):
    """Count the HTTP/1.1 response exactly, including status line and headers."""
    headers = "X-Hug-Table: recent_posts\r\n" if fragment else ""
    request = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAccept-Encoding: identity\r\n{headers}Connection: close\r\n\r\n"
    with socket.create_connection(("127.0.0.1", port), timeout=3) as conn:
        conn.sendall(request.encode())
        with conn.makefile("rb") as stream:
            response = stream.read()
    head, _, body = response.partition(b"\r\n\r\n")
    head = head.lower()
    if (
        not head.startswith(b"http/1.1 200 ")
        or b"content-type: text/html" not in head
        or f"content-length: {len(body)}".encode() not in head.split(b"\r\n")
        or b"content-encoding:" in head
    ):
        raise RuntimeError("Expected identity HTML with matching Content-Length")
    text = body.decode()
    validate(name, text, path)
    return {
        "response": len(response),
        "body": len(body),
        "script_bytes": sum(
            len(s) for s in re.findall(rb"<script\b.*?</script>", body, flags=re.DOTALL)
        ),
        "script_policy": b"script-src " in head,
        "cookie": b"set-cookie:" in head,
    }


def documents(name):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        stage(root, name)
        with MONITOR["RELOAD"]["supervisor"](root) as (_, port):
            result = {"home": payload(port, name)}
            if name == "table":
                # IDs 25..6, then 5..1. Each request uses a fresh connection without cookies.
                older = "/?cursor.recent_posts=6"
                result["older"] = payload(port, name, older)
                result["refresh"] = payload(port, name, fragment=True)
                result["older_refresh"] = payload(port, name, older, fragment=True)
    return result


def trial(root, name, reuse):
    before = stage(root, name)
    snapshots = {}
    seen = set()
    first = ""
    cpu = COMMON["cpu_ns"]()
    supervisor = MONITOR["RELOAD"]["supervisor"]
    with supervisor(root) as (child, port):
        start = time.perf_counter_ns()
        for i in range(1, CAP + 1):
            _, issued = read(port, name, first if reuse else "")
            if i == 1:
                first = issued
            if bool(first) != bool(issued) or (not reuse and issued in seen):
                raise RuntimeError("Inconsistent cookie issuance")
            if issued:
                seen.add(issued)
            if i in (1, 100, 256, 384, CAP):
                snapshots[str(i)] = MONITOR["checkpoint"](child.pid, start)
        time.sleep(5)
        snapshots["quiet"] = MONITOR["checkpoint"](child.pid, start)
        visitor, _ = read(port, name, boundary=True)
        returning = read(port, name, first)[0] if first else None
        snapshots["final"] = MONITOR["checkpoint"](child.pid, start)
        if len({MONITOR["identity"](s["worker"]) for s in snapshots.values()}) != 1:
            raise RuntimeError("Worker changed during stationary trial")
    elapsed_cpu = COMMON["cpu_ns"]() - cpu
    if child.returncode or not MONITOR["gone"](snapshots["final"]["worker"]):
        raise RuntimeError("Worker did not exit")
    with supervisor(root) as (child, port):
        restarted, cookie = read(port, name)
        if cookie and cookie in seen:
            raise RuntimeError("Previous cookie issued after restart")
    if child.returncode or (before is not None and before != EDITS["rows"](root)):
        raise RuntimeError("Exit or database check failed")
    return {
        "samples": snapshots,
        "cpu_ns": elapsed_cpu,
        "reads": CAP,
        "unique_cookies": len(seen),
        "fresh": visitor,
        "returning": returning,
        "restart": restarted,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--display-only", action="store_true")
    mode_group.add_argument("--table-only", action="store_true")
    mode_group.add_argument("--payload", action="store_true")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Linux procfs required")
    for key in list(os.environ):
        if key.startswith(("HUG_", "PYTHON")):
            del os.environ[key]
    env = COMMON["environment"]()
    del env["commands"], env["expected_stdout"]
    data = {"environment": env}
    if args.payload:
        data.update({name: documents(name) for name in ("display", "blog", "table")})
        args.output.write_text(json.dumps(data, indent=2) + "\n")
        return
    names = ("board", "blog")
    if args.display_only:
        names = ("display",)
    elif args.table_only:
        names = ("table",)
    for name in names:
        for mode in ("reuse", "discard"):
            with tempfile.TemporaryDirectory() as project:
                row = trial(Path(project), name, mode == "reuse")
            data.setdefault(name, {})[mode] = row
            print(
                name,
                mode,
                row["unique_cookies"],
                row["fresh"],
                row["returning"],
                row["restart"],
                flush=True,
            )
    args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == "__main__":
    main()
