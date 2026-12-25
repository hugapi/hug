"""Check inert replies with and without an attached controller on disposable Linux browsers."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from playwright.sync_api import Error, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from browser import VIEWPORT, project
from pss import PROC, chromium_role, identity, memory
from renderer import SETUP, templates
from session import wheel_hash
from startup import HUG, fingerprint, generate, server

FLAGS = [
    "--enable-automation",
    "--window-size=1440,940",
    "--disable-background-networking",
    "--no-proxy-server",
    "--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1",
]
APP = b'<!doctype html><iframe id="preview" sandbox="allow-same-origin"></iframe><script src="/trial.js"></script>'


def fixture():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / generate(root, 100)
        source.write_bytes(project(200)[0])
        other = min(p for p in root.rglob("*.py") if p != source)
        other.write_bytes(
            b'open("imported", "w").close()\ndef short_quote(units: int): return units\n'
        )
        before = fingerprint(root)
        with server(
            root, HUG, "design", ".", "--no-open", python=sys.executable
        ) as url:
            items = templates(url)
        if fingerprint(root) != before:
            raise ValueError("Project changed")
        return before, items


def snapshot(root, token, exe):
    if identity(root) != token or not (root / "exe").samefile(exe):
        raise ValueError("Browser changed")
    found = []
    pending = [(root, token[0])]
    visited = set()
    while pending:
        child, parent = pending.pop()
        if child in visited:
            continue
        visited.add(child)
        before = identity(child)
        if before[0] != parent:
            raise ValueError("Invalid process ancestry")
        if (child / "exe").samefile(exe) and chromium_role(child) == "renderer":
            found.append(memory(child))
        for path in (child / "task").glob("*/children"):
            pending.extend(
                (PROC / pid, int(child.name)) for pid in path.read_text().split()
            )
        if identity(child) != before:
            raise ValueError("Trial process changed")
    (renderer,) = found
    return renderer


def handler(state, items, blocks):
    replies = {f["request"].encode(): f["text"].encode() for f in items}
    script = (
        """
(async()=>{
  const setup=("""
        + SETUP
        + """);
  const fixture="""
        + json.dumps(items, ensure_ascii=False)
        + """;
  if(await setup({fixture,token:"fixture"})!==200)throw Error();
  for (let i=0;i<="""
        + str(blocks)
        + """;i++){
    const row=await window.replay({fetching:true,painting:true,cycles:5});
    if(row.count!==30)throw Error();
    const ack=await fetch("/sample",{method:"POST",body:String(i)});
    if(!ack.ok)throw Error();
    await ack.text();
  }
})().catch(()=>fetch("/failed",{method:"POST",body:"failed"}))
"""
    ).encode()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def log_message(self, *args):
            pass

        def send(self, data, kind="text/plain"):
            self.send_response(200)
            self.send_header("Content-Type", kind + ";charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; connect-src 'self'; frame-src 'self'; style-src 'unsafe-inline'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host") != state["host"]:
                return self.send_error(403)
            if self.path == "/":
                return self.send(APP, "text/html")
            if self.path == "/trial.js":
                return self.send(script, "text/javascript")
            self.send_error(404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "-1"))
            if (
                self.headers.get("Host") != state["host"]
                or self.headers.get("Origin") != state["origin"]
                or not 0 <= n <= 4096
            ):
                return self.send_error(403)
            body = self.rfile.read(n)
            if self.path == "/api" and body in replies:
                state["posts"] += 1
                return self.send(replies[body], "application/json")
            i = len(state["samples"])
            if (
                self.path == "/sample"
                and body == str(i).encode()
                and state["posts"] == 30 * (i + 1)
            ) and state["ready"].wait(5):
                try:
                    row = snapshot(*state["process"])
                    state["samples"].append(row)
                    self.send(b"ok")
                    if i == blocks:
                        state["end"].set()
                    return
                except (OSError, ValueError):
                    pass
            state["failed"] = True
            state["end"].set()
            self.send_error(400)

    return Handler


def attached(browser):
    cdp = browser.new_browser_cdp_session()
    (pid,) = [
        p["id"]
        for p in cdp.send("SystemInfo.getProcessInfo")["processInfo"]
        if p["type"] == "browser"
    ]
    argv = cdp.send("Browser.getBrowserCommandLine")["arguments"]
    cdp.detach()
    root = PROC / str(pid)
    executable = (root / "exe").resolve(strict=True)
    if executable.name not in {"chrome-headless-shell", "headless_shell"} or not Path(
        argv[0]
    ).samefile(executable):
        raise ValueError("Expected an isolated Chromium shell")
    args = [
        a
        for a in argv[1:]
        if a.startswith("--")
        and not a.startswith(
            ("--user-data-dir", "--remote-debugging", "--no-startup-window")
        )
    ]
    if not set(FLAGS) <= set(args):
        raise ValueError("Missing local launch options")
    return root, executable, args


@contextmanager
def launch(pw, config, state, kind):
    url = state["origin"] + "/"
    if kind == "attached":
        with pw.chromium.launch(args=FLAGS) as browser:
            root, exe, args = attached(browser)
            if (exe, args) != config:
                raise ValueError("Changed browser launch")
            state["process"] = (root, identity(root), exe)
            state["ready"].set()
            page = browser.new_page(viewport=VIEWPORT)
            page.goto(url)
            yield lambda: page.wait_for_timeout(100)
    else:
        exe, args = config
        with (
            tempfile.TemporaryDirectory() as profile,
            subprocess.Popen(
                [exe, *args, "--user-data-dir=" + profile, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=profile,
            ) as child,
        ):
            try:
                root = PROC / str(child.pid)
                state["process"] = (root, identity(root), exe)
                state["ready"].set()

                def wait():
                    if child.poll() is not None:
                        raise ValueError("Shell stopped")
                    state["end"].wait(0.1)

                yield wait
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=5)


def trial(pw, config, kind, items, blocks):
    state = {
        "end": Event(),
        "ready": Event(),
        "samples": [],
        "failed": False,
        "posts": 0,
    }
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), handler(state, items, blocks)
    ) as service:
        service.daemon_threads = True
        state["host"] = "127.0.0.1:" + str(service.server_port)
        state["origin"] = "http://" + state["host"]
        thread = Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            with launch(pw, config, state, kind) as wait:
                deadline = monotonic() + 60 + 3 * blocks
                while not state["end"].is_set():
                    if monotonic() > deadline:
                        raise ValueError("Timed out")
                    wait()
        finally:
            service.shutdown()
            thread.join(5)
    if state["failed"] or len(state["samples"]) != blocks + 1:
        raise ValueError("Incomplete private replay")
    return {"kind": kind, "samples": state["samples"], "posts": state["posts"]}


def main(args):
    tree, items = fixture()
    with sync_playwright() as pw:
        with pw.chromium.launch(args=FLAGS) as browser:
            _, exe, flags = attached(browser)
            config = (exe, flags)
            print(
                json.dumps(
                    {
                        "tree": tree,
                        "options": vars(args),
                        "chromium": browser.version,
                        "revision": exe.parents[1].name,
                        "explicit_cache_flags": [
                            a
                            for a in flags
                            if a in ("--disable-cache", "--disable-application-cache")
                        ],
                        "affinity": sorted(os.sched_getaffinity(0)),
                        "driver": hashlib.sha256(
                            Path(__file__).read_bytes()
                        ).hexdigest(),
                        "wheels": {
                            pkg: wheel_hash(pkg) for pkg in ("hug", "hug-designer")
                        },
                    }
                ),
                flush=True,
            )
        kinds = ["standalone", "attached"]
        for i in range(args.repeats):
            for kind in kinds if i % 2 == 0 else reversed(kinds):
                print(
                    json.dumps(
                        {"repeat": i, **trial(pw, config, kind, items, args.blocks)}
                    ),
                    flush=True,
                )
    print(json.dumps({"complete": True}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blocks", type=int, default=1)
    p.add_argument("--repeats", type=int, default=1)
    args = p.parse_args()
    if min(vars(args).values()) < 1:
        p.error("Use positive counts")
    try:
        main(args)
    except Error as error:
        raise SystemExit(f"Browser check failed ({type(error).__name__})") from None
