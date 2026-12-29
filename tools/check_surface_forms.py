"""Exercise the installed Ledger entry screen with AT-SPI on virtual KWin."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flutter"))
from native_smoke import controls, isolate, running, wait

URL = "http://127.0.0.1:8731"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python", type=Path)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument(
        "--journal",
        action="store_true",
        help="Install the full Ledger tarball supplied as binary",
    )
    args = parser.parse_args()
    journal = vars(args).pop("journal")
    python, ledger, binary, capture = (path.absolute() for path in vars(args).values())
    if not (ledger / "site" / "index.html").is_file():
        parser.error(
            "Ledger needs its web client. Run hug build . --platform web "
            "--output site in the Ledger copy before this check."
        )
    capture.mkdir()
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        isolate(Path(d), stack, width=1320, height=930)
        os.environ["TMPDIR"] = d
        if journal:
            subprocess.run(["tar", "xzf", binary], check=True)
            subprocess.run(["sh", "install.sh", Path(d) / "release"], check=True)
            binary = Path(d) / "release/current/ledger"
        ui = controls("org.hugtrial.ledger" if journal else "org.hugtrial.ledgerentry")

        def visible(text):
            return any(text in (n.get_name() or "") for n in ui.nodes())

        def snap(name):
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", capture / f"{name}.png"],
                check=True,
                timeout=12,
            )

        def ready():
            try:
                with urlopen(URL, timeout=1) as response:
                    return response.status == 200
            except OSError:
                return False

        def submit():
            ui.tap("button", "Record entry")

        log = stack.enter_context((capture / "service.log").open("w"))
        with subprocess.Popen(
            [python, "-I", "app.py"], cwd=ledger, stdout=log, stderr=log
        ) as server:
            try:
                wait(lambda: server.poll() is None and ready(), "No ASGI server")
                with running(binary):
                    ui.enter("Description", "Clay" if journal else "Paper")
                    if journal:
                        ui.enter("Amount (USD)", "1000000.01")
                        submit()
                        wait(
                            lambda: visible("Outside limits."),
                            "Missing dollar limits",
                        )
                        assert ui.value("Amount (USD)") == "1000000.01"
                        snap("limit")
                    ui.enter("Amount (USD)", "0")
                    if journal:
                        wait(
                            lambda: not visible("Outside limits."), "Stale range error"
                        )
                    assert (
                        "POST /api/record HTTP"
                        not in (capture / "service.log").read_text()
                    )
                    submit()
                    wait(lambda: visible("Entry rejected"), "Missing Python rejection")
                    assert ui.value("Description") == ("Clay" if journal else "Paper")
                    snap("rejected")
                    ui.enter("Amount (USD)", "-1.25")
                    submit()
                    if journal:
                        wait(lambda: visible("Saved on this device"), "Save")
                        wait(lambda: visible("$1,178.75"), "Total")
                        wait(
                            lambda: (
                                ui.value("Description") == ""
                                and ui.value("Amount (USD)") == ""
                            ),
                            "Reset confirmed fields",
                        )
                        ui.enter("Filter transactions", "Clay")
                        wait(
                            lambda: (
                                visible("FILTERED TOTAL")
                                and not visible("Illustration")
                            ),
                            "Filter",
                        )
                        snap("filtered")
                        ui.tap("button", "Undo")
                        wait(lambda: visible("No matching entries"), "Undo")
                        ui.tap("button", "Redo")
                        wait(lambda: visible("-$1.25"), "Redo")
                    else:
                        wait(lambda: visible('"cents":-125'), "Missing cents result")
                        assert visible('"label":"Paper"')
                    snap("accepted")
            finally:
                server.terminate()
        assert (capture / "service.log").read_text().count("POST /api/record HTTP") == 2
        wait(lambda: not list(ui.nodes()), "Close first app")
        requests = []
        responses = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(self.path)
                if self.headers.get("Transfer-Encoding") == "chunked":
                    body = bytearray()
                    while size := int(self.rfile.readline(), 16):
                        body.extend(self.rfile.read(size))
                        assert self.rfile.readline() == b"\r\n"
                    assert self.rfile.readline() == b"\r\n"
                else:
                    body = self.rfile.read(int(self.headers["Content-Length"]))
                assert json.loads(body) == {"label": "Ink", "cents": 180}
                if len(requests) > 1:
                    responses.append("dropped")
                    return
                self.send_response(307)
                self.send_header("Location", URL + "/unreviewed")
                self.end_headers()
                responses.append("redirect")

            def do_GET(self):
                requests.append(self.path)
                self.send_error(405)

        with ThreadingHTTPServer(("127.0.0.1", 8731), Handler) as stub:
            thread = threading.Thread(target=stub.serve_forever, daemon=True)
            thread.start()
            try:
                with running(binary):
                    if journal:
                        wait(lambda: visible("$1,178.75") and visible("Clay"), "Reopen")
                        snap("reopened")
                    ui.enter("Description", "Ink")
                    ui.enter("Amount (USD)", "1.80")
                    submit()
                    wait(lambda: visible("Outcome unknown"), "Missing ambiguous result")
                    assert requests == ["/api/record"]
                    assert visible("I checked the outcome")
                    assert responses == ["redirect"]
                    snap("uncertain")
                    ui.tap("button", "I checked the outcome")
                    wait(lambda: not visible("Outcome unknown"), "Confirmation missing")
                    assert requests == ["/api/record"]
                    submit()
                    wait(lambda: visible("Outcome unknown"), "Disconnect lost")
                    assert responses == ["redirect", "dropped"]
                    assert requests == ["/api/record"] * 2
            finally:
                stub.shutdown()
                thread.join(5)
        print(
            "Native form passed Python rejection, retained draft, typed cents, redirect refusal and dropped response"
        )


if __name__ == "__main__":
    main()
