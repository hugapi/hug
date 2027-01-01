"""Only an explicit pre-effect refusal is a retryable application outcome."""

import json
import re
import runpy
import tempfile
import unittest
from contextlib import chdir, redirect_stderr
from html import escape
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from hug._worker import fixture_http

import hug
import test_runtime
from test_page_cases import section
from test_runtime import api_request, request, server

GUIDE = Path(__file__).resolve().parents[1] / "research/busy.md"
APP = GUIDE.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
MESSAGE = "The application is busy. Wait a moment, then submit again."
BUSY = {"code": "busy", "error": MESSAGE}
TITLE = 'A & B <"draft">'

PAGE = """
def history():
    with Path("reads").open("a") as log:
        print("read", file=log)
    return [{"status":"current"}]

@hug.page("/")
def home():
    order = hug.form(reserve, clear_on_success=["title"], focus_on_success="title")
    return hug.column(
        order,
        hug.table(history, key="linked", columns=["status"], refresh_on=order.success),
        hug.table(history, key="other", columns=["status"]),
    )
"""

LIFECYCLE = """
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
import hug

def record(event):
    with Path("events").open("a") as log:
        print(event, file=log)

@contextmanager
def acquire(request):
    phase = request.authorization
    record("start")
    if phase == "start":
        raise hug.Busy()
    try:
        yield phase
    finally:
        record("cleanup")
        if phase == "cleanup":
            raise hug.Busy()
        if phase == "both":
            raise RuntimeError("private-detail")

@asynccontextmanager
async def asynchronous(request):
    with acquire(request) as phase:
        yield phase

@hug.post("/sync", provide={"_phase": acquire})
def save(*, _phase):
    record("handler")
    if _phase in ("handler", "both"):
        raise hug.Busy() from RuntimeError("private-detail")
    record("write")
    return "saved"

@hug.post("/async", provide={"_phase": asynchronous})
async def submit(*, _phase):
    return save(_phase=_phase)
"""


class BusyTests(unittest.TestCase):
    cli = test_runtime.RuntimeTests.cli

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "app.py"
        self.script.write_text(APP, encoding="utf-8")
        self.pause = self.root / "paused"
        self.pause.touch()
        self.orders = self.root / "orders"

    def test_direct_exception_and_deliberate_cli_retry(self):
        with chdir(self.root):
            reserve = runpy.run_path(str(self.script))["reserve"]
            with self.assertRaises(hug.Busy):
                reserve(TITLE)
        refused = self.cli("reserve", TITLE, code=75)
        self.assertEqual(refused.stdout, "")
        self.assertIn(MESSAGE, refused.stderr)
        self.assertNotIn(TITLE, refused.stderr)
        self.assertNotIn("Traceback", refused.stderr)
        self.assertFalse(self.orders.exists())
        self.pause.unlink()
        self.assertEqual(self.cli("reserve", TITLE).stdout.strip(), "Reserved")
        self.assertEqual(self.orders.read_text(encoding="utf-8"), f"1 {TITLE}\n")

    def test_json_refusal_distinct_from_bad_input_and_success(self):
        with server(self.root, "reserve", api=True) as host:

            def submit(copies):
                return api_request(
                    host, "/reserve", json.dumps({"title": TITLE, "copies": copies})
                )

            self.assertEqual(submit("wrong")[0], 400)
            status, body = submit(3)
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(body), BUSY)
            self.assertFalse(self.orders.exists())
            self.pause.unlink()
            self.assertEqual(submit(0)[0], 400)
            self.assertEqual(submit(3), (200, b'"Reserved"'))
            self.assertEqual(self.orders.read_text(encoding="utf-8"), f"3 {TITLE}\n")

    def test_drafts_survive_without_invoking_any_reader(self):
        self.script.write_text(APP + PAGE, encoding="utf-8")
        reads = self.root / "reads"
        for composed, partial in ((False, False), (True, False), (True, True)):
            with (
                self.subTest(composed=composed, partial=partial),
                server(
                    self.root, "app.py" if composed else "reserve", dev=composed
                ) as host,
            ):
                self.pause.touch()
                self.orders.unlink(missing_ok=True)
                status, cookie, html = request(host)
                self.assertEqual(status, 200)
                fields = dict(
                    re.findall(
                        r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html
                    )
                )
                headers = {"Cookie": cookie.split(";")[0]}
                if partial:
                    headers["X-Hug-Form"] = "reserve"
                draft = fields | {"title": TITLE, "copies": "3"}
                if composed:
                    self.assertTrue(reads.exists())
                    reads.unlink()
                status, _, page = request(host, draft, **headers)
                self.assertEqual(status, 503)
                form = section(page, "form", "reserve") if composed else page
                self.assertIn("Temporarily unavailable", form)
                self.assertIn(MESSAGE, form)
                self.assertIn(f'value="{escape(TITLE)}"', form)
                self.assertRegex(form, r'name="copies"[^>]*value="3"')
                self.assertNotIn('aria-invalid="true"', form)
                self.assertNotIn('data-hug-table="', page)
                self.assertNotIn("data-success", form)
                self.assertFalse(reads.exists())
                self.assertFalse(self.orders.exists())
                self.pause.unlink()
                status, _, page = request(host, draft, **headers)
                if composed:
                    self.assertEqual(status, 303)
                    status, _, page = request(host, **headers)
                    self.assertEqual(
                        reads.read_text().splitlines(), ["read"] * (1 if partial else 2)
                    )
                    reads.unlink()
                self.assertEqual(status, 200)
                self.assertIn("Reserved", page)
                self.assertEqual(
                    self.orders.read_text(encoding="utf-8"), f"3 {TITLE}\n"
                )

    def test_message_text_does_not_determine_the_outcome(self):
        self.script.write_text(
            APP
            + f"""
def send(title: str):
    if title == "change":
        raise hug.InputError("title", {MESSAGE!r})
    reserve(title)
    raise RuntimeError("private-detail")
""",
            encoding="utf-8",
        )
        self.pause.unlink()
        with server(self.root, "send") as host:
            _, cookie, html = request(host)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            for title, expected in (("change", 400), ("unknown", 500)):
                status, _, body = request(
                    host,
                    {"title": title, "_hug_csrf": token},
                    Cookie=cookie.split(";")[0],
                )
                self.assertEqual(status, expected)
                self.assertNotIn("Temporarily unavailable", body)
                self.assertNotIn("private-detail", body)
                if title == "change":
                    self.assertIn('data-code="input_error"', body)
                    self.assertIn(MESSAGE, body)
                    self.assertFalse(self.orders.exists())
                else:
                    self.assertNotIn(MESSAGE, body)
                    self.assertIn("verify any changes", body.lower())
                    self.assertEqual(self.orders.read_text(), "1 unknown\n")

    def test_only_handler_can_signal_busy_and_cleanup_must_succeed(self):
        self.script.write_text(LIFECYCLE, encoding="utf-8")
        events = self.root / "events"
        with server(self.root, "app.py", dev=True) as host:
            for route in ("/sync", "/async"):
                for phase in ("start", "handler", "cleanup", "both", "ok"):
                    with self.subTest(route=route, phase=phase):
                        events.unlink(missing_ok=True)
                        status, body = api_request(
                            host, route, "{}", Authorization=phase
                        )
                        expected = ["start"]
                        if phase != "start":
                            expected.append("handler")
                            if phase in ("cleanup", "ok"):
                                expected.append("write")
                            expected.append("cleanup")
                        self.assertEqual(events.read_text().splitlines(), expected)
                        if phase == "handler":
                            self.assertEqual(status, 503)
                            self.assertEqual(json.loads(body), BUSY)
                        elif phase == "ok":
                            self.assertEqual((status, body), (200, b'"saved"'))
                        else:
                            self.assertEqual(status, 500)
                            self.assertNotIn(MESSAGE.encode(), body)
                            self.assertNotIn(b"private-detail", body)

    def test_ambiguous_failures_after_a_write_are_never_busy(self):
        class Specific(hug.Busy):
            pass

        writes = []

        def save(failure: str):
            writes.append(failure)
            if failure == "unknown":
                raise RuntimeError("private-detail")
            if failure == "subclass":
                raise Specific()
            if failure == "arguments":
                raise hug.Busy("private-detail")
            return 1

        def reject_result(_):
            raise hug.Busy()

        for failure in ("unknown", "subclass", "arguments", "projection"):
            with self.subTest(failure=failure), redirect_stderr(StringIO()):
                payload = json.dumps({"failure": failure})
                if failure == "projection":
                    with patch(
                        "hug._response.compile_result", return_value=reject_result
                    ):
                        status, _, body = fixture_http(save, payload)
                else:
                    status, _, body = fixture_http(save, payload)
                self.assertEqual(status, 500)
                self.assertNotIn(MESSAGE, body)
                self.assertNotIn("private-detail", body)
        self.assertEqual(writes, ["unknown", "subclass", "arguments", "projection"])
