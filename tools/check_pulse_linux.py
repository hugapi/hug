"""Install a trusted Pulse tarball and exercise monitoring on virtual KWin."""

import argparse
import os
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flutter"))
from native_smoke import controls, isolate, running, wait

HOST = ("127.0.0.1", 8732)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("python", "service", "archive", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    python, service, archive, output = (
        value.absolute() for value in vars(args).values()
    )
    output.mkdir()
    with tempfile.TemporaryDirectory() as scratch, ExitStack() as stack:
        root = Path(scratch)
        isolate(root, stack, width=1280, height=900)
        os.environ["TMPDIR"] = scratch
        subprocess.run(["tar", "xzf", archive], check=True)
        subprocess.run(["sh", "install.sh", root / "release"], check=True)
        ui = controls("org.hugtrial.pulse")

        def visible(text):
            return any(text in (node.get_name() or "") for node in ui.nodes())

        def state(text):
            wait(lambda: visible(text), text)

        def picture(name):
            time.sleep(0.2)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", output / (name + ".png")],
                check=True,
                timeout=12,
            )

        log = stack.enter_context((output / "service.log").open("w"))
        with subprocess.Popen(
            [python, "-I", "app.py"], cwd=service, stdout=log, stderr=log
        ) as server:
            try:

                def ready():
                    if server.poll() is not None:
                        raise AssertionError("Pulse service did not start")
                    try:
                        with urlopen("http://127.0.0.1:8732/", timeout=1) as r:
                            return r.status == 200
                    except OSError:
                        return False

                wait(ready, "Pulse service")
                stack.enter_context(running(root / "release/current/pulse"))
                state("3 / 60 samples")
                state("Live")
                picture("live")
                state("Scale 0–")
                time.sleep(15)
                picture("history")
                ui.tap("button", "Pause")
                state("Paused")

                def count():
                    return (
                        (output / "service.log")
                        .read_text()
                        .count("GET /api/sample HTTP")
                    )

                before = count()
                time.sleep(2.2)
                assert before >= 3 and count() == before
                picture("paused")
                ui.tap("button", "Resume")
                wait(lambda: count() > before, "Resume")
                state("Live")
            finally:
                server.terminate()
        state("Reconnecting")
        picture("offline")
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                code, body = [
                    (403, b'{"secret":"private detail"}'),
                    (307, b"{}"),
                    (429, b"{}"),
                    (200, b'{"value":123,"cpus":' + b"1" * 17000 + b"}"),
                    (200, b'{"value":8.25,"cpus":6,"secret":"private detail"}'),
                ][min(len(requests) - 1, 4)]
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                if code == 307:
                    self.send_header("Location", "/should-not-follow")
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(HOST, Handler) as backend:
            thread = threading.Thread(target=backend.serve_forever, daemon=True)
            thread.start()
            try:
                for number, label in enumerate(
                    [
                        "Access denied",
                        "Check endpoint",
                        "Rate limited",
                        "Invalid sample",
                    ],
                    1,
                ):
                    state(label)
                    assert not visible("private detail")
                    time.sleep(1.1)
                    assert requests == ["/api/sample"] * number, requests
                    ui.tap("button", "Try again")
                state("Live")
                state("8.25")
                assert not visible("private detail")
                assert set(requests) == {"/api/sample"}
                picture("resumed")
            finally:
                backend.shutdown()
                thread.join()
        print(
            "Installed Pulse passed live, pause, reconnect, refusal, redirect, size limit and recovery checks."
        )


if __name__ == "__main__":
    main()
