"""A cached table description must never retain a previous account."""

import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from test_generated_actor import AUTH
from test_page_cases import link
from test_runtime import request, server

APP = """
import asyncio
from pathlib import Path

import hug

def record(event):
    with Path("events").open("a") as log:
        print(event, file=log)

def identify(request):
    account = {"test a": "Ada", "test b": "Lin"}.get(request.authorization)
    if not account or Path("revoked").exists():
        raise PermissionError
    record("identify " + account)
    return account

def save(text: str, *, _actor):
    record("save " + _actor)

def summary(_actor, **extra):
    record(f"summary {_actor}")
    assert not extra
    return [{"text": _actor + " summary", "_owner": "private-marker"}]

async def history(*, cursor, limit, _actor: str):
    await asyncio.sleep(0)
    record(f"history {_actor} {cursor} {limit}")
    # The cursor must be checked against the verified account on every read.
    next_page = {"Ada": "one", "Lin": "two"}[_actor]
    if cursor is not None and cursor != next_page:
        raise PermissionError
    label = " earlier" if cursor else " latest"
    return hug.Page([{"text": _actor + label}], next_cursor=None if cursor else next_page)

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    if Path("read-only").exists():
        return hug.table(history, columns=["text"], page_size=1)
    editor = hug.form(save)
    return hug.column(
        editor,
        hug.table(summary, columns=["text"], refresh_on=editor.success),
        hug.table(history, columns=["text"], page_size=1),
    )

def shared(**kwargs):
    record("shared")
    return [{"text": "unexpected kwargs" if kwargs else "shared rows"}]

@hug.page("/shared", provide={"_actor": identify})
def public_board(*, _actor):
    return hug.table(shared)

@hug.page("/missing")
def no_provider():
    return hug.table(summary)
"""

ADA = {"Authorization": "test a"}
LIN = {"Authorization": "test b"}
HISTORY = {"X-Hug-Table": "history"}


class ScopedReaders(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP)
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def events(self):
        file = self.root / "events"
        return file.read_text().splitlines() if file.exists() else []

    def test_guide_slices_only_the_current_accounts_rows(self):
        guide = Path(__file__).resolve().parents[1] / "docs/scoped-readers.md"
        source = (
            guide.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
        )
        (self.root / "guide.py").write_text(source, encoding="utf-8")
        (self.root / "auth.py").write_text(AUTH)
        with server(self.root, "guide.py", dev=True) as host:
            status, cookie, page = request(host, path="/tasks", **ADA)
            self.assertEqual(status, 200)
            self.assertIsNone(cookie)
            self.assertIn("Plan workshop", page)
            self.assertNotIn("Reserve room", page)
            older = link(page, "mine", "older")
            headers = {"X-Hug-Table": "mine"}
            self.assertIn(
                "Reserve room", request(host, path=older, **headers, **ADA)[2]
            )
            status, _, page = request(host, path=older, **headers, **LIN)
            self.assertEqual(status, 200)
            self.assertNotIn("Reserve room", page)
            self.assertIn(
                "Edit invitation", request(host, path="/tasks", **headers, **LIN)[2]
            )

    def test_read_only_visit_retires_refresh_scope_of_the_open_form(self):
        status, cookie, page = request(self.host, **ADA)
        self.assertEqual(status, 200)
        headers = ADA | {"Cookie": cookie.split(";")[0]}
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        refresh = headers | HISTORY | {"X-Hug-Scope": token}
        self.assertEqual(request(self.host, **refresh)[0], 200)

        # Keep the same reader, key, path and account. Only the writer disappears.
        (self.root / "read-only").touch()
        status, cookie, page = request(self.host, **headers)
        self.assertEqual(status, 200)
        self.assertIsNone(cookie)
        self.assertNotIn("_hug_csrf", page.split("<script")[0])
        self.assertIn("Ada latest", page)
        before = self.events()
        status, _, body = request(self.host, **refresh)
        self.assertEqual(status, 409)
        self.assertNotIn("Ada latest", body)
        self.assertEqual(self.events(), before + ["identify Ada"])

        status, cookie, rows = request(self.host, **HISTORY, **LIN)
        self.assertEqual(status, 200)
        self.assertIsNone(cookie)
        self.assertIn("Lin latest", rows)
        self.assertNotIn("Ada", rows)

    def test_account_change_rebinds_cached_readers_and_checks_old_cursor(self):
        status, cookie, page = request(self.host, **ADA)
        self.assertEqual(status, 200)
        self.assertIn("Ada summary", page)
        self.assertIn("Ada latest", page)
        self.assertNotIn("private-marker", page)
        older = link(page, "history", "older")
        headers = HISTORY | {"Cookie": cookie.split(";")[0]}
        status, _, page = request(self.host, path=older, **headers, **ADA)
        self.assertEqual(status, 200)
        self.assertIn("Ada earlier", page)
        self.assertNotIn("Ada summary", page)
        status, _, page = request(self.host, path=older, **headers, **LIN)
        self.assertEqual(status, 403)
        self.assertNotIn("Ada", page)
        status, _, page = request(self.host, **headers, **LIN)
        self.assertEqual(status, 200)
        self.assertIn("Lin latest", page)
        self.assertNotIn("Ada", page)
        self.assertEqual(
            self.events(),
            [
                "identify Ada",
                "summary Ada",
                "history Ada None 1",
                "identify Ada",
                "history Ada one 1",
                "identify Lin",
                "history Lin one 1",
                "identify Lin",
                "history Lin None 1",
            ],
        )

    def test_only_the_success_linked_reader_runs_after_submission(self):
        _, cookie, page = request(self.host, **LIN)
        form = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        headers = LIN | {
            "Cookie": cookie.split(";")[0],
            "X-Hug-Form": form["_hug_form"],
        }
        self.assertEqual(request(self.host, form | {"text": "test"}, **headers)[0], 303)
        status, _, result = request(self.host, **headers)
        self.assertEqual(status, 200)
        self.assertIn("Lin summary", result)
        self.assertNotIn("Lin latest", result)
        self.assertEqual(
            self.events(),
            [
                "identify Lin",
                "summary Lin",
                "history Lin None 1",
                "identify Lin",
                "save Lin",
                "identify Lin",
                "summary Lin",
            ],
        )

    def test_only_verified_identity_can_reach_the_reader(self):
        self.assertEqual(request(self.host, **HISTORY)[0], 403)
        self.assertEqual(request(self.host, path="/missing", **ADA)[0], 403)
        self.assertEqual(request(self.host, path="/?_actor=Ada", **LIN)[0], 400)
        conn = HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        conn.putrequest("GET", "/")
        conn.putheader("Authorization", "test a")
        conn.putheader("Authorization", "test b")
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 400)
        self.assertEqual(self.events(), [])
        headers = LIN | HISTORY | {"X-Actor": "Ada"}
        status, _, page = request(self.host, **headers)
        self.assertEqual(status, 200)
        self.assertIn("Lin latest", page)
        self.assertNotIn("Ada", page)
        (self.root / "revoked").touch()
        self.assertEqual(request(self.host, **headers)[0], 403)
        self.assertEqual(self.events(), ["identify Lin", "history Lin None 1"])

    def test_parallel_requests_do_not_share_identity(self):
        def load(headers):
            return request(self.host, **headers, **HISTORY)

        with ThreadPoolExecutor(max_workers=4) as pool:
            pages = list(pool.map(load, [ADA, LIN] * 4))
        for (status, _, page), (present, absent) in zip(
            pages, [("Ada", "Lin"), ("Lin", "Ada")] * 4, strict=True
        ):
            self.assertEqual(status, 200)
            self.assertIn(f"{present} latest", page)
            self.assertNotIn(absent, page)

    def test_kwargs_does_not_opt_into_account_injection(self):
        status, _, page = request(self.host, path="/shared", **ADA)
        self.assertEqual(status, 200)
        self.assertIn("shared rows", page)
        self.assertEqual(self.events(), ["identify Ada", "shared"])

    def test_invalid_actor_declarations_never_run(self):
        for parameters in ("_actor, /", "*_actor", "**_actor", "_actor='default'"):
            with self.subTest(parameters=parameters):
                source = APP.replace(
                    "summary(_actor, **extra)", f"summary({parameters})"
                )
                (self.root / "other.py").write_text(source)
                with server(self.root, "other.py", dev=True) as host:
                    self.assertEqual(request(host, **ADA)[0], 500)
                self.assertNotIn("summary", " ".join(self.events()))
