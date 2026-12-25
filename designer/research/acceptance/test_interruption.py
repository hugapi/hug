"""Interrupt one disposable Linux editor. Check its independent development server."""

import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_actor_runtime import AUTH, INTENT, PROVIDER, SCOPED
from test_runtime import HUG, api, environment, protocol_args, request, server
from test_stub_runtime import SIGNATURE, SOURCE

MEMBER = {"Authorization": "test writer"}
PAGE = b"""import hug
from actions import calculate_shipping


@hug.page("/shipping")
def estimate():
    form = hug.form(calculate_shipping)
    return hug.column(
        hug.heading("Shipping estimate"),
        form,
    )
"""


@contextmanager
def interruptible(root):
    """Keep the direct process handle so only our native editor receives the signal."""
    command = [
        HUG.with_name("hug-designer"),
        "--project",
        root,
        "--hug",
        HUG,
        *protocol_args(),
        "--no-open",
    ]
    with subprocess.Popen(
        command,
        cwd=root,
        env=environment(sys.executable),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            if not select.select([child.stdout], [], [], 10)[0]:
                raise TimeoutError("Editor did not report its local address")
            url = urlsplit(child.stdout.readline().strip())
            if (
                url.scheme != "http"
                or url.hostname != "127.0.0.1"
                or not url.port
                or not url.fragment
            ):
                raise RuntimeError("No editor session on loopback")
            yield child, url
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)


def sample(url, path, headers, body=None):
    conn = HTTPConnection(url.hostname, url.port, timeout=3)
    try:
        conn.request("POST" if body else "GET", path, body, headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def classify(url, path, headers, first, second):
    status, body = sample(url, path, headers)
    if status == 503 and b"did not run" in body:
        return "paused"
    if status == 200:
        for (a, b), (c, d), state in [
            (first, second, "before"),
            (second, first, "after"),
        ]:
            if a in body and b in body and c not in body and d not in body:
                return state
    raise AssertionError(f"Mixed or unexpected {status} response at {path}")


@contextmanager
def observing(url, path, headers, first, second):
    observations = Counter()
    stop = Event()
    errors = []

    def poll():
        try:
            while not stop.is_set():
                state = classify(url, path, headers, first, second)
                if state == "before" and observations["paused"]:
                    raise AssertionError("Retired worker served another response")
                if state == "after" and not observations["paused"]:
                    raise AssertionError("Worker skipped the pending stage")
                observations[state] += 1
                stop.wait(0.02)
        except (AssertionError, HTTPException, OSError) as error:
            errors.append(error)

    def await_state(state):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if errors:
                raise errors[0]
            if observations[state] > 0:
                return
            time.sleep(0.02)
        raise AssertionError(f"Missing {state} from {observations}")

    thread = Thread(target=poll)
    thread.start()
    try:
        await_state("before")
        yield await_state
        await_state("after")
    finally:
        stop.set()
        thread.join(5)
        print(path, dict(observations), flush=True)
    if errors:
        raise errors[0]


@unittest.skipUnless(sys.platform == "linux", "Linux process interruption rehearsal")
class Interruption(unittest.TestCase):
    def setUp(self):
        driver = self.enterContext(sync_playwright())
        self.browser = driver.chromium.launch()
        self.addCleanup(self.browser.close)
        self.python = Path(os.environ["GUIBUILDER_HUG_ONLY_PYTHON"])
        self.hug = self.python.with_name("hug")
        subprocess.run(
            [
                self.python,
                "-I",
                "-c",
                "import importlib.util; assert importlib.util.find_spec('hug_designer') is None",
            ],
            check=True,
            timeout=10,
        )
        self.temp = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Recovery "))
        )
        self.root = self.temp / "work"
        self.root.mkdir()
        self.app = self.root / "board.py"
        self.auth = self.root / "auth.py"
        self.tasks = self.root / "tasks.py"
        self.actions = self.root / "actions.py"
        self.page = self.root / "app.py"
        self.entries = self.root / "entries"
        self.entries.write_bytes(b'["Lin","sample"]\n["Ada","private-canary"]\n')
        self.auth.write_bytes(AUTH)
        self.tasks.write_bytes(
            SCOPED.replace(
                b'return [{"text": text}',
                b'return [{"text": "Rows A"}] + [{"text": text}',
            )
        )

    def dev(self, file):
        return server(self.root, self.hug, "dev", file.name, python=self.python)

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def author(self):
        intent = deepcopy(INTENT)
        intent["path"] = "board.py"
        children = intent["root"]["children"]
        children[1]["columns"] = ["text"]
        children[1]["page_size"] = 10
        children.insert(0, {"kind": "heading", "text": "Board A", "level": 1})
        with self.editor() as url:
            draft = {"intent": intent, "actor": PROVIDER}
            review = api(url, "create", mode="review", **draft)
            self.assertIn("auth.identify", str(review["review"]))
            target = api(
                url,
                "create",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                **draft,
            )["target"]
            undo = api(url, "history", target=target)
            saved = self.app.read_bytes()
            changed = AUTH.replace(b'"test moderator": "Ada", ', b"")
            self.assertNotEqual(changed, AUTH)
            self.auth.write_bytes(changed)
            api(url, "history", target=target, digest=undo["digest"], status=409)
            self.assertEqual(self.app.read_bytes(), saved)
            self.assertEqual(self.auth.read_bytes(), changed)
            self.assertFalse((self.root / "imported").exists())

    def board(self, url):
        request(url, status=403)
        request(url, headers={"Authorization": "test moderator"}, status=403)
        body, _ = request(url, headers=MEMBER)
        self.assertIn("sample", body)
        self.assertNotIn("private-canary", body)
        self.assertNotIn('name="_actor"', body)

    def interrupt_pair(self):
        with interruptible(self.root) as (child, url):
            p = self.browser.new_page()
            p.set_default_timeout(6000)
            p.goto(url.geturl())
            p.get_by_role("dialog").get_by_role("button", name="New function").click()
            p.get_by_label("Create a page for this function").check()
            p.get_by_label("Page function").fill("estimate")
            p.get_by_label("Route", exact=True).fill("/shipping")
            p.get_by_label("Page heading").fill("Shipping estimate")
            p.get_by_role("button", name="Review function").click()
            expect(p.locator(".proposed-file h3")).to_have_text(
                ["actions.py", "app.py"]
            )
            expect(p.locator(".review-block")).to_contain_text("NotImplementedError")
            expect(p.locator(".review-block")).to_contain_text("No access provider")
            p.locator(".ack input").check()
            self.assertFalse(self.actions.exists())
            self.assertFalse(self.page.exists())
            stop = Event()

            def interrupt():
                deadline = time.monotonic() + 8
                while not stop.is_set() and time.monotonic() < deadline:
                    if self.actions.exists():
                        child.kill()
                        return

            observer = Thread(target=interrupt)
            observer.start()
            try:
                p.get_by_role("button", name="Save function").press("Enter")
                self.assertEqual(child.wait(timeout=10), -signal.SIGKILL)
            finally:
                stop.set()
                observer.join(10)
                p.close()
        self.assertEqual(self.actions.read_bytes(), SOURCE.encode())
        self.assertFalse(
            self.page.exists(),
            "Missed interruption boundary. Rerun in a fresh project.",
        )
        [marker] = self.root.glob(".guibuilder-*.recovery")
        self.assertRegex(marker.name, r"^\.guibuilder-[0-9a-f]{32}\.recovery$")
        self.assertTrue(marker.is_dir() and not marker.is_symlink())
        self.assertEqual((marker / "1.new").read_bytes(), PAGE)
        entries = json.loads((marker / "review.json").read_bytes())["changes"]
        for entry, path, data in zip(
            entries, ["actions.py", "app.py"], [SOURCE.encode(), PAGE], strict=True
        ):
            self.assertEqual(entry["file"], path)
            self.assertIsNone(entry["before"])
            self.assertEqual(entry["after"], hashlib.sha256(data).hexdigest())
        return marker

    def blocked(self, marker):
        # Inspect a newly opened editor. Even an independently valid, reviewed
        # write and explicit trust must leave the incomplete project alone.
        with self.editor() as url:
            page = self.browser.new_page()
            page.goto(url.geturl())
            page.keyboard.press("Escape")
            notice = page.locator("#save-recovery")
            expect(notice).to_contain_text(marker.name)
            expect(notice).not_to_contain_text("private-canary")
            page.close()
            project = api(url, "project")
            self.assertEqual(project["recovery"], [marker.name])
            self.assertNotIn("unfinished private-canary", str(project))
            draft = {
                "signature": SIGNATURE | {"path": "other.py", "name": "another_quote"}
            }
            review = api(url, "stub", mode="review", **draft)
            message = api(
                url,
                "stub",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **draft,
            )
            self.assertIn("interrupted", message)
            self.assertFalse((self.root / "other.py").exists())
            [target] = [
                i for i, t in enumerate(project["targets"]) if t["name"] == "home"
            ]
            choice = {
                "target": target,
                "revision": api(url, "open", target=target)["revision"],
            }
            approval = api(url, "runreview", **choice)["approval"]
            message = api(
                url, "run", **choice, approval=approval, trust=True, status=409
            )
            self.assertIn("interrupted", message)
            self.assertFalse(api(url, "runstatus")["running"])

    def hold(self, url, path, headers):
        time.sleep(0.75)
        for body in (None, b"x=1"):
            status, data = sample(url, path, headers, body)
            self.assertEqual(status, 503)
            self.assertIn(b"did not run", data)
            self.assertNotIn(b"private-canary", data)

    def test_interrupted_pair_then_single_file(self):
        self.author()
        initial = self.entries.read_bytes()
        with self.dev(self.app) as board:
            self.board(board)
            with observing(
                board, "/", MEMBER, (b"Board A", b"Rows A"), (b"Board B", b"Rows B")
            ) as wait:
                marker = self.interrupt_pair()
                self.blocked(marker)
                # A marker alone does not pause the already-loaded generation.
                self.board(board)
                snapshot = shutil.copytree(self.root, self.temp / "saved group")
                self.assertFalse((snapshot / self.page.name).exists())
                # Deliberately split a separate, watched change while the
                # pending group is still present. Both halves are runnable.
                self.app.write_bytes(
                    self.app.read_bytes().replace(b"Board A", b"Board B")
                )
                wait("paused")
                self.hold(board, "/", MEMBER)
                self.tasks.write_bytes(
                    self.tasks.read_bytes().replace(b"Rows A", b"Rows B")
                )
                # Supply the missing module from the trusted, independent fixture.
                # Never follow a path or execute code read from the marker.
                with self.page.open("xb") as stream:
                    stream.write(PAGE)
                self.assertEqual(self.actions.read_bytes(), SOURCE.encode())
                self.hold(board, "/", MEMBER)
                marker.rename(self.temp / "inspected group")
            self.board(board)
            self.assertEqual(self.entries.read_bytes(), initial)

        # Finish only the known placeholder, then challenge a second watcher
        # with a deliberately incomplete single-file stage.
        self.actions.write_bytes(
            SOURCE.replace(
                "raise NotImplementedError",
                "return weight * (4.5 if international else 1.25)",
            ).encode()
        )
        with self.dev(self.page) as shipping:
            with observing(
                shipping,
                "/shipping",
                {},
                (b"Shipping estimate", b'name="international"'),
                (b"Express estimate", b'name="express"'),
            ) as wait:
                marker = self.root / (".guibuilder-" + "Fd" * 16 + ".tmp")
                marker.write_bytes(b"unfinished private-canary")
                self.blocked(marker)
                shutil.copytree(self.root, self.temp / "saved stage")
                self.actions.write_bytes(
                    self.actions.read_bytes().replace(b"international", b"express")
                )
                wait("paused")
                self.hold(shipping, "/shipping", {})
                self.page.write_bytes(
                    PAGE.replace(b"Shipping estimate", b"Express estimate")
                )
                self.hold(shipping, "/shipping", {})
                self.assertEqual(marker.read_bytes(), b"unfinished private-canary")
                marker.rename(self.temp / "inspected stage")
            self.submit(shipping)

        with self.dev(self.app) as board:
            self.board(board)
            self.assertEqual(self.entries.read_bytes(), initial)

    def submit(self, url):
        path = "/shipping"
        html, cookie = request(url, path)
        body = dict(re.findall(r'name="(_hug_\w+)" value="([^"]+)"', html))
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Cookie": cookie.split(";")[0],
        }
        request(
            url,
            path,
            urlencode(body | {"weight": "10", "express": "true"}),
            headers,
            303,
        )
        self.assertIn("45.0", request(url, path, headers=headers)[0])


if __name__ == "__main__":
    unittest.main()
