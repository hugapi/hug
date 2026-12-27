"""Two disposable clients exercise the installed HTML application on loopback."""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Barrier
from urllib.parse import urlencode

__all__ = []


@contextmanager
def _server(folder):
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug.exe" if os.name == "nt" else "hug"
    )
    address = folder / "url"
    with (
        address.open("w") as output,
        subprocess.Popen(
            [binary, "web", "--html", "--no-open", "file.py"],
            cwd=folder,
            stdout=output,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        ) as child,
    ):
        try:
            deadline = time.monotonic() + 10
            while child.poll() is None and time.monotonic() < deadline:
                first, end, _ = address.read_bytes().partition(b"\n")
                if end:
                    match = re.fullmatch(
                        rb"http://127\.0\.0\.1:([0-9]{1,5})/", first.rstrip(b"\r")
                    )
                    if not match:
                        raise RuntimeError("Expected a local workshop server.")
                    yield int(match[1])
                    return
                time.sleep(0.03)
            raise RuntimeError("Local workshop did not start.")
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()


class _Client:
    def __init__(self, port, token):
        self.port = port
        self.headers = {"Authorization": "Bearer " + token}
        self.csrf = None

    def visit(self, action=None, *, expect=200, **fields):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            if action:
                data = urlencode(dict(_hug_form=action, _hug_csrf=self.csrf, **fields))
                conn.request(
                    "POST",
                    "/",
                    data,
                    {
                        **self.headers,
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                )
            else:
                conn.request("GET", "/", headers=self.headers)
            response = conn.getresponse()
            html = response.read().decode()
            _check(self.headers["Authorization"].removeprefix("Bearer ") not in html)
            _check("_created" not in html)
            if response.status != expect:
                raise RuntimeError(
                    f"Expected HTTP {expect}, received {response.status}."
                )
            cookie = response.getheader("Set-Cookie")
            if cookie:
                self.headers["Cookie"] = cookie.split(";")[0]
            if not action and expect == 200:
                self.csrf = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            return html
        finally:
            conn.close()


def _check(condition):
    if not condition:
        raise RuntimeError("Unexpected workshop state.")


def _trial(folder):
    tokens = {name: secrets.token_hex(32) for name in ("Ada", "Lin")}
    members = {
        name: {"token": token, "expires": time.time() + 120}
        for name, token in tokens.items()
    }
    sessions = folder / "sessions.json"
    sessions.write_text(json.dumps(members))
    shutil.copy(Path(__file__).with_name("file.py"), folder)
    with _server(folder) as port:
        _Client(port, secrets.token_hex(32)).visit(expect=403)
        ada, lin = (_Client(port, token) for token in tokens.values())
        ada.visit()
        lin.visit()
        ada.visit("record", note="Forged", _actor="Lin", expect=400)
        ada.visit("record", note="Oak", expect=303)
        for client in (ada, lin):
            _check(
                "<td>1</td><td>1</td><td>Oak</td><td>Ada</td><td>Ada</td>"
                in client.visit()
            )
        print("Ada recorded Oak. Lin refreshed and saw it. An outsider was denied.")
        lin.visit("correct", entry=1, revision=1, replacement="Pine", expect=303)
        stale = ada.visit("correct", entry=1, revision=1, replacement="Ash", expect=400)
        _check("Refresh and review" in stale)
        _check(
            "<td>1</td><td>2</td><td>Pine</td><td>Ada</td><td>Lin</td>" in ada.visit()
        )
        ada.visit("correct", entry=1, revision=2, replacement="Ash", expect=303)
        print(
            "Lin corrected Oak to Pine. Ada's stale edit was refused. She reviewed revision 2 and saved Ash."
        )
        ready = Barrier(2, timeout=5)

        def add(client, note):
            ready.wait()
            client.visit("record", note=note, expect=303)

        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(add, ada, "Elm")
            add(lin, "Fir")
            first.result()
        del members["Lin"]
        sessions.write_text(json.dumps(members))
        denied = lin.visit("record", note="private-denied-marker", expect=403)
        _check("private-denied-marker" not in denied and "<tbody>" not in denied)
        lin.visit("correct", entry=1, revision=3, replacement="Revoked", expect=403)
        print(
            "Two concurrent additions succeeded. Revoked access blocked another write."
        )
    with _server(folder) as port:
        fresh = _Client(port, tokens["Ada"])
        page = fresh.visit()
        _check(page.count("<tbody>") == 1 and page.count("<tr>") == 4)
        for row in (
            "<td>1</td><td>3</td><td>Ash</td><td>Ada</td><td>Ada</td>",
            "<td>1</td><td>Elm</td><td>Ada</td><td>Ada</td>",
            "<td>1</td><td>Fir</td><td>Lin</td><td>Lin</td>",
        ):
            _check(page.count(row) == 1)
        lin = _Client(port, tokens["Lin"])
        lin.visit(expect=403)
        missing = fresh.visit(
            "correct", entry=9, revision=1, replacement="Missing", expect=400
        )
        _check("Refresh and review" in missing)
        _check(fresh.visit().count("<tr>") == 4)
        members["Ada"]["expires"] = 0
        sessions.write_text(json.dumps(members))
        _check("<tbody>" not in fresh.visit(expect=403))
        print(
            "After restart there were exactly three rows. The expired session was denied."
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        _trial(Path(root))
