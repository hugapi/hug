"""Explicit corrections across installed interfaces, including real page sessions."""

import json
import re
import tempfile
import unittest
from html import escape
from pathlib import Path

import hug
import test_runtime
from test_page_cases import section
from test_runtime import api_request, request, server

MESSAGE = 'Use a <smaller> file & try "again".'
DRAFT = "review & revise"
SOURCE = f"""from pathlib import Path
import hug

def submit(text: str, copies: int = 1):
    with Path("calls").open("a", encoding="utf-8") as calls:
        print(text, file=calls)
    if text == {DRAFT!r}:
        raise hug.InputError("text", {MESSAGE!r}) from ValueError("internal-detail")
    if text == "ordinary":
        raise ValueError("internal-detail")
    if text == "unknown":
        raise hug.InputError("missing_field", "internal-detail")
    if text == "private":
        raise hug.InputError("_actor", "internal-detail")
    if text == "multiline":
        raise hug.InputError("text", "internal-detail\\nnot a correction")
    if text == "blank":
        raise hug.InputError("text", "   ")
    if text == "control":
        raise hug.InputError("text", "internal-detail\\x1b")
    if text == "oversize":
        raise hug.InputError("text", "internal-detail" + "X"*512)
    if text == "boundary":
        raise hug.InputError("text", "e\\u0301"*256)
    return "accepted"

def history():
    with Path("reads").open("a") as log:
        print("read", file=log)
    return [{{"status": "Current"}}]

@hug.page("/")
def home():
    primary = hug.form(submit, key="primary", clear_on_success=["text"], focus_on_success="text")
    alternate = hug.form(submit, key="other")
    return hug.column(primary, alternate, hug.table(history, columns=["status"], refresh_on=primary.success))
"""


PROTECTED = r"""
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
import hug

def record(stage):
    with Path("calls").open("a") as log:
        print(stage, file=log)

def step(stage, failure):
    record(stage)
    if failure == stage:
        raise hug.InputError("text", "private correction " + stage)

@contextmanager
def resource(request):
    failure = request.authorization
    step("acquire", failure)
    try:
        yield failure
    finally:
        step("cleanup", failure)

@asynccontextmanager
async def async_resource(request):
    with resource(request) as failure:
        yield failure

@hug.post("/sync", provide={"_failure": resource})
def protected(text: str, *, _failure):
    step("handler", _failure)
    return "done"

@hug.post("/async", provide={"_failure": async_resource})
async def scoped(text: str, *, _failure):
    step("handler", _failure)
    return "done"

@hug.post("/plain")
async def plain(text: str):
    record("plain")
    raise hug.InputError("text", "Use a smaller file.")
"""


class InputErrorTests(unittest.TestCase):
    cli = test_runtime.RuntimeTests.cli

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(SOURCE, encoding="utf-8")

    def calls(self):
        path = self.root / "calls"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_local_exception_and_command_status(self):
        self.assertIsInstance(hug.InputError("text", MESSAGE), ValueError)
        bad = self.cli("submit", DRAFT, code=2)
        self.assertEqual(bad.stdout, "")
        self.assertIn("text (input_error)", bad.stderr)
        self.assertIn(MESSAGE, bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)
        self.assertNotIn("internal-detail", bad.stderr)
        for text in ("ordinary", "unknown"):
            self.assertFalse(self.cli("submit", text, code=1).stdout)
        self.assertEqual(self.cli("submit", "ok").stdout.strip(), "accepted")
        self.assertEqual(self.calls(), [DRAFT, "ordinary", "unknown", "ok"])

    def test_http_uses_the_binding_envelope_after_dispatch(self):
        with server(self.root, "submit", api=True) as host:

            def post(text, copies=1):
                return api_request(
                    host, "/submit", json.dumps({"text": text, "copies": copies})
                )

            status, body = post(DRAFT, "wrong")
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(body)["errors"][0]["code"], "invalid_integer")
            self.assertEqual(self.calls(), [])
            for text, message in ((DRAFT, MESSAGE), ("boundary", "e\u0301" * 256)):
                status, body = post(text)
                self.assertEqual(status, 400)
                self.assertEqual(
                    json.loads(body),
                    {
                        "errors": [
                            {
                                "source": "body",
                                "field": "text",
                                "code": "input_error",
                                "message": message,
                            }
                        ]
                    },
                )
            failures = [
                "ordinary",
                "unknown",
                "private",
                "blank",
                "control",
                "multiline",
                "oversize",
            ]
            for text in failures:
                status, body = post(text)
                self.assertEqual(status, 500, text)
                self.assertNotIn(b"internal-detail", body)
                self.assertNotIn(b"missing_field", body)
                self.assertNotIn(b"input_error", body)
            self.assertEqual(post("ok"), (200, b'"accepted"'))
            self.assertEqual(self.calls(), [DRAFT, "boundary", *failures, "ok"])

    def load(self, host, composed=False):
        status, cookie, page = request(host)
        self.assertEqual(status, 200)
        form = section(page, "form", "primary") if composed else page
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form)
        )
        self.assertIn("_hug_csrf", fields)
        return cookie.split(";")[0], fields | {"copies": "3"}

    def check_correction(self, form):
        field = re.search(r'<input [^>]*name="text"[^>]*>', form)[0]
        field_id = re.search(r'id="([^"]+)"', field)[1]
        self.assertIn('aria-invalid="true"', field)
        self.assertIn('data-code="input_error"', field)
        self.assertIn(f'aria-describedby="{field_id}-error"', field)
        self.assertIn(f'href="#{field_id}"', form)
        self.assertIn(f'id="{field_id}-error"', form)
        self.assertIn(f'value="{escape(DRAFT)}"', field)
        self.assertRegex(form, r'name="copies"[^>]*value="3"')
        self.assertIn(escape(MESSAGE), form)
        self.assertNotIn("<smaller>", form)
        self.assertNotIn("internal-detail", form)
        self.assertNotIn("data-success", form)
        self.assertNotIn("<pre", form)

    def test_standalone_failed_submission_keeps_fields(self):
        with server(self.root, "submit") as host:
            cookie, fields = self.load(host)
            status, _, page = request(host, fields | {"text": DRAFT}, Cookie=cookie)
            self.assertEqual(status, 400)
            self.check_correction(page)
            self.assertEqual(self.calls(), [DRAFT])
            status, _, page = request(host, fields | {"text": "ok"}, Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn('<pre id="hug-result">accepted</pre>', page)
            self.assertEqual(self.calls(), [DRAFT, "ok"])

    def test_page_and_fragment_keep_only_the_submitted_error(self):
        with server(self.root, "app.py", dev=True) as host:
            history = []
            for partial in [False, True]:
                cookie, fields = self.load(host, composed=True)
                headers = {"X-Hug-Form": "primary"} if partial else {}
                reads = (self.root / "reads").read_bytes()
                status, _, page = request(
                    host, fields | {"text": DRAFT}, Cookie=cookie, **headers
                )
                self.assertEqual(status, 400)
                self.check_correction(section(page, "form", "primary"))
                history.append(DRAFT)
                self.assertEqual(self.calls(), history)
                if partial:
                    self.assertNotIn('data-hug-form="other"', page)
                    self.assertNotIn('data-hug-table="history"', page)
                    self.assertEqual((self.root / "reads").read_bytes(), reads)
                else:
                    other = section(page, "form", "other")
                    self.assertNotIn("input_error", other)
                    self.assertNotIn(escape(DRAFT), other)
                # Only the corrected submission can clear the field or trigger success.
                status, _, _ = request(
                    host, fields | {"text": "ok"}, Cookie=cookie, **headers
                )
                self.assertEqual(status, 303)
                status, _, page = request(host, Cookie=cookie, **headers)
                self.assertEqual(status, 200)
                primary = section(page, "form", "primary")
                self.assertIn("data-success", primary)
                self.assertIn("<pre>accepted</pre>", primary)
                self.assertRegex(primary, r'name="text"[^>]*value=""')
                self.assertNotIn("input_error", primary)
                self.assertIn("Current", section(page, "section", "history"))
                history.append("ok")
                self.assertEqual(self.calls(), history)

    def test_internal_exceptions_never_become_field_messages(self):
        for composed in [False, True]:
            with server(
                self.root, "app.py" if composed else "submit", dev=composed
            ) as host:
                for text in ["ordinary", "unknown", "private"]:
                    cookie, fields = self.load(host, composed)
                    headers = {"X-Hug-Form": "primary"} if composed else {}
                    status, _, page = request(
                        host, fields | {"text": text}, Cookie=cookie, **headers
                    )
                    self.assertEqual(status, 500)
                    self.assertIn("No result was available", page)
                    self.assertNotIn("internal-detail", page)
                    self.assertNotIn("missing_field", page)
                    self.assertNotIn("input_error", page)

    def test_protected_calls_keep_all_lifecycle_failures_private(self):
        (self.root / "app.py").write_text(PROTECTED, encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            expected = []
            for path in ["/sync", "/async"]:
                for phase in ["acquire", "handler", "cleanup", "ok"]:
                    with self.subTest(path=path, phase=phase):
                        status, body = api_request(
                            host, path, '{"text":"draft"}', Authorization=phase
                        )
                        if phase == "ok":
                            self.assertEqual((status, body), (200, b'"done"'))
                        else:
                            self.assertEqual(status, 500)
                            self.assertNotIn(b"private correction", body)
                            self.assertNotIn(b"input_error", body)
                            self.assertNotIn(b"done", body)
                        expected.append("acquire")
                        if phase != "acquire":
                            expected.extend(["handler", "cleanup"])
                        self.assertEqual(self.calls(), expected)

            status, body = api_request(host, "/plain", '{"text":"draft"}')
            self.assertEqual(status, 400)
            self.assertEqual(
                json.loads(body),
                {
                    "errors": [
                        {
                            "source": "body",
                            "field": "text",
                            "code": "input_error",
                            "message": "Use a smaller file.",
                        }
                    ]
                },
            )
            self.assertEqual(self.calls(), [*expected, "plain"])
