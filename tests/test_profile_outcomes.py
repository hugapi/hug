"""Compare exported route counters with independently observed HTTP outcomes."""

import importlib.util
import json
import os
import re
import socket
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import test_busy_storage
import test_capacity
import test_form_identity
from test_runtime import HUG, request, server_process


class ProfileOutcomes(unittest.TestCase):
    submit = test_capacity.CapacityTests.submit
    hold = test_capacity.CapacityTests.hold
    release = test_capacity.CapacityTests.release
    refused = test_capacity.CapacityTests.refused
    assert_writes = test_capacity.CapacityTests.assert_writes

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.root / "samples.jsonl"

    def profile(self, app):
        (self.root / "app.py").write_text(app)
        (self.root / "public").mkdir()
        url = self.root / "url"
        log = self.root / "log"
        child = self.enterContext(
            server_process(
                [HUG, "profile", "app.py", "--export", self.output.name],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                output=url,
                errors=log,
            )
        )
        deadline = time.monotonic() + 10
        while child.poll() is None and time.monotonic() < deadline:
            line = url.read_text()
            if "\n" in line:
                self.host = urlsplit(line.splitlines()[0]).netloc
                return
            time.sleep(0.01)
        self.fail(log.read_text())

    def snapshot(self, method, route, count):
        # At powers of two the local writer emits a snapshot without shutdown.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            contents = self.output.read_bytes()
            for line in contents.split(b"\n")[:-1]:
                item = json.loads(line)
                if (item["method"], item["route"], item["requests"]) == (
                    method,
                    route,
                    count,
                ):
                    return item
            time.sleep(0.01)
        self.fail(f"Missing {method} {route} snapshot at {count} requests")

    def test_component_binding_and_action_outcomes_are_distinct(self):
        self.profile("""
from pathlib import Path
import hug

def submit(units: int, tags: list[str]):
    with Path("calls").open("a") as calls:
        print(units, file=calls)
    if units == 1:
        raise hug.InputError("units", "private-correction")
    if units == 2:
        raise hug.Busy()
    if units == 3:
        raise RuntimeError("private-error")
    if units == 4:
        raise PermissionError("private-denial")
    return "private-result"

@hug.page("/")
def home():
    return hug.form(submit, key="private_form")
""")
        status, cookie, page = request(self.host)
        self.assertEqual(status, 200)
        cookie = cookie.split(";")[0]
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        form = {"_hug_form": "private_form", "_hug_csrf": token, "tags": "private-tag"}
        for extra, expected in (
            ({"units": "private-invalid"}, 400),
            ({"units": "1"}, 400),
            ({"units": "2"}, 503),
            ({"units": "3"}, 500),
            ({"units": "4"}, 403),
            ({"_hug_edit": "add:tags"}, 200),
            ({"_hug_csrf": "stale", "units": "5"}, 403),
            ({"units": "5"}, 303),
        ):
            self.assertEqual(
                request(self.host, form | extra, Cookie=cookie)[0], expected
            )
        self.assertEqual((self.root / "calls").read_text().splitlines(), list("12345"))
        # Both 400s bind. Only the second reaches the application.
        # Neither editing the list nor submitting a stale token binds.
        outcomes = [
            "form_rejected",
            "form_busy",
            "form_failed",
            "form_denied",
            "form_success",
        ]
        for count, bindings, actions in ((1, 1, 0), (2, 2, 1), (4, 4, 3), (8, 6, 5)):
            stages = self.snapshot("POST", "/", count)["stages"]
            self.assertEqual(stages["form_binding"]["n"], bindings)
            self.assertEqual(
                {k: v["n"] for k, v in stages.items() if k in outcomes},
                dict.fromkeys(outcomes[:actions], 1),
            )
        for log in (self.output, self.root / "log"):
            text = log.read_text()
            for hidden in (token, cookie, "private-", "private_form", "Traceback"):
                self.assertNotIn(hidden, text)

    def test_table_stages_count_reads_even_when_the_page_hides_the_error(self):
        self.profile("""
import hug

def empty():
    return []

def unavailable():
    raise RuntimeError("private-detail")

def restricted():
    raise PermissionError("private-access")

@hug.page("/books/{section}")
def books(section: str):
    if section == "closed":
        raise PermissionError
    reader = restricted if section == "members" else unavailable
    return hug.column(
        hug.table(empty, key="first", columns=["title"]),
        hug.table(reader, key="private_shelf", columns=["title"]),
        hug.table(empty, key="last", columns=["title"]),
    )
""")
        route = "/books/{section}"
        for headers in ({}, {"X-Hug-Table": "private_shelf"}):
            status, _, page = request(self.host, path="/books/private-title", **headers)
            self.assertEqual(status, 200)
            self.assertIn("Could not load this table", page)
            self.assertNotIn("private-detail", page)
        stages = self.snapshot("GET", route, 2)["stages"]
        self.assertEqual(stages["table_read"]["n"], 2)
        self.assertEqual(stages["table_failed"]["n"], 2)
        self.assertNotIn("table_denied", stages)
        self.assertEqual(stages["render"]["n"], 2)
        self.assertEqual(stages["document"]["n"], 1)

        # The page guard stops before any table. A reader denial stops
        # after the first placement, before the last one can run.
        for path in ("/books/closed", "/books/members"):
            self.assertEqual(request(self.host, path=path)[0], 403)
        stages = self.snapshot("GET", route, 4)["stages"]
        self.assertEqual(stages["table_read"]["n"], 3)
        self.assertEqual(stages["table_failed"]["n"], 2)
        self.assertEqual(stages["table_denied"]["n"], 1)
        self.assertEqual(stages["render"]["n"], 3)
        self.assertEqual(stages["document"]["n"], 1)
        for log in (self.output, self.root / "log"):
            text = log.read_text()
            self.assertNotIn("private-", text)
            self.assertNotIn("private_shelf", text)
            self.assertNotIn("Traceback", text)

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "requires hug[templates]")
    def test_template_binding_counts_invalid_input_before_admission(self):
        templates = self.root / "templates"
        templates.mkdir()
        (templates / "quote.html").write_text("<p>{{ total }}</p>")
        self.profile("""
import hug

@hug.page("/books/{book}", template="quote.html")
def quote(book: str, units: int):
    return {"total": units * 2}
""")
        path = "/books/private-title?units="
        status, _, page = request(self.host, path=path + "3")
        self.assertEqual((status, page), (200, "<p>6</p>"))
        self.assertEqual(request(self.host, path=path + "private-draft")[0], 400)
        stages = self.snapshot("GET", "/books/{book}", 2)["stages"]
        self.assertEqual(stages["binding"]["n"], 2)
        self.assertEqual(stages["admission"]["n"], 1)
        self.assertEqual(stages["callback"]["n"], 1)
        self.assertNotIn("private-", self.output.read_text())

    def test_completed_identity_checks_do_not_report_lost_writes(self):
        self.profile(test_form_identity.APP)
        self.assertEqual(request(self.host, path="/cost")[0], 403)
        status, header, page = request(self.host, path="/cost", Authorization="test a")
        self.assertEqual(status, 200)
        cookie = header.split(";")[0]
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        for auth, units, expected in [
            ("test a", "draft-canary", 400),
            ("test b", "3", 403),
            ("broken", "3", 500),
            ("test a", "3", 200),
        ]:
            fields = {"_hug_csrf": token, "units": units}
            response = request(
                self.host, fields, path="/cost", Cookie=cookie, Authorization=auth
            )
            self.assertEqual(response[0], expected)
        self.assertEqual((self.root / "writes").read_text(), "Ada 3\n")
        get = self.snapshot("GET", "/cost", 2)
        post = self.snapshot("POST", "/cost", 4)
        for row in (get, post):
            self.assertEqual(row["abandoned"], 0, row)
            self.assertEqual(row["unknown_writes"], 0)
            self.assertEqual(row["active"], 0)
            self.assertEqual(row["stages"]["identity"]["n"], row["requests"])
        self.assertEqual(post["stages"]["admission"]["n"], 5)
        self.assertEqual(post["stages"]["callback"]["n"], 1)
        for hidden in (token, cookie, "test a", "Ada", "canary"):
            self.assertNotIn(hidden, self.output.read_text())

    def test_store_refusal_after_admission_does_not_imply_exhausted_capacity(self):
        self.profile(test_busy_storage.APP)
        with closing(sqlite3.connect(self.root / "library.db")) as lock:
            lock.execute("CREATE TABLE books(title TEXT NOT NULL)")
            status, cookie, page = request(self.host)
            self.assertEqual(status, 200)
            headers = {"Cookie": cookie.split(";")[0]}
            form = dict(
                re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', page)
            )
            draft = form | {"title": "Atlas"}
            lock.execute("BEGIN EXCLUSIVE")
            self.assertEqual(request(self.host, draft, **headers)[0], 503)
            self.assertEqual(lock.execute("SELECT * FROM books").fetchall(), [])
            lock.rollback()
            self.assertEqual(request(self.host, draft, **headers)[0], 303)
            self.assertEqual(
                lock.execute("SELECT * FROM books").fetchall(), [("Atlas",)]
            )
        row = self.snapshot("POST", "/", 2)
        self.assertEqual(row["refused"], 1)
        self.assertEqual(row["capacity_refused"], 0)
        self.assertEqual(row["unknown_writes"], 0)
        self.assertEqual(row["stages"]["page"]["n"], 2)
        self.assertNotIn("queue_wait", row["stages"])
        self.assertNotIn("recovery", row["stages"])
        # Neither the busy response nor the redirect reads the table.
        self.assertFalse(any(key.startswith("table_") for key in row["stages"]))
        self.assertIn("Atlas", request(self.host, **headers)[2])
        self.assertEqual(self.snapshot("GET", "/", 2)["stages"]["table_read"]["n"], 2)
        self.assertNotIn("Atlas", self.output.read_text())
        self.assertIn(
            "POST / requests=2 refused=1 capacity_refused=0 ",
            (self.root / "log").read_text(),
        )

    def test_disconnected_write_counts_once_and_expired_wait_never_runs(self):
        self.listener = self.enterContext(socket.socket())
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(5)
        port = self.listener.getsockname()[1]
        self.profile(test_capacity.APP.replace("PORT", str(port)))
        pending = [self.hold(i) for i in range(test_capacity.CAPACITY)]
        client, gate = pending[0]
        client.close()
        # Keep all slots occupied across independent probes. Check the
        # disconnect was observed before letting its handler commit.
        for ticket in range(100, 116):
            self.refused(ticket)
        full = self.snapshot("POST", "/write", 16)
        self.assertEqual(full["active"], 16)
        self.assertEqual(full["abandoned"], 1)
        self.assertEqual(full["queue_expired"], 16)
        self.assertEqual(full["stages"]["queue_wait"]["n"], 16)
        gate.sendall(b"+")
        self.assertEqual(gate.recv(1), b"!")
        for ticket, call in enumerate(pending[1:], 1):
            self.release(ticket, call)
        self.release(16, self.hold(16))
        self.assert_writes(range(17))
        # Sixteen successes including recovery, plus sixteen refusals.
        # The disconnected write committed without an HTTP response.
        drained = self.snapshot("POST", "/write", 32)
        self.assertEqual(drained["refused"], 16)
        self.assertEqual(drained["capacity_refused"], 16)
        self.assertIn(
            "POST /write requests=32 refused=16 capacity_refused=16 ",
            (self.root / "log").read_text(),
        )
        self.assertEqual(drained["abandoned"], 1)
        self.assertEqual(drained["unknown_writes"], 1)
        self.assertEqual(drained["deadlines"], 0)
        self.assertEqual(drained["active"], 0)
        self.assertEqual(drained["queued"], 0)
        self.assertEqual(drained["queue_cancelled"], 0)
        self.assertEqual(drained["stages"]["callback"]["n"], 17)
        self.assertEqual(drained["stages"]["admission"]["n"], 33)
        self.assertEqual(drained["stages"]["recovery"]["n"], 1)
