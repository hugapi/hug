"""Exercise private parameters and identity changes against a live worker."""

import re
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import api_request, request, server

APP = """
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
import hug

def record(event):
    with Path("events").open("a") as log:
        print(event, file=log)

def identify(request):
    if Path("revoked").exists() or request.authorization not in ("test a", "test b"):
        raise PermissionError(request.authorization)
    return {"test a": "Ada", "test b": "Lin"}[request.authorization]

@contextmanager
def resource(request):
    record("open")
    try:
        yield "resource"
    finally:
        record("close")

@hug.post("/save", provide={"_db":resource, "_actor":identify})
async def save(n:int, *, _db, _actor):
    record(f"{_db} {_actor} {n}")
    if n == 0:
        raise PermissionError("private")
    if n < 0:
        raise ValueError("private")
    return n

def send(message:str, *, _actor):
    if message == "deny":
        raise PermissionError("private")
    record(f"{_actor} {message}")
    return _actor

@dataclass(frozen=True)
class Reader:
    actor:str = field(compare=False)
    def __call__(self):
        if Path("hidden").exists():
            raise PermissionError("private")
        return [{"owner":self.actor}]

@hug.page("/", provide={"_actor":identify})
def home(*, _actor):
    return hug.column(hug.form(send), hug.table(Reader(_actor), key="owners"))
"""


class Providers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "site_app.py").write_text(APP)
        self.events = self.root / "events"
        self.host = self.enterContext(server(self.root, "site_app.py", dev=True))

    def test_async_acquisition_and_cleanup(self):
        def post(body, token="test a"):
            return api_request(self.host, "/save", body, Authorization=token)

        for payload in ('{"n":"a"}', '{"n":1,"_actor":"Lin"}'):
            self.assertEqual(post(payload)[0], 400)
        self.assertFalse(self.events.exists())
        self.assertEqual(post('{"n":2}', "denied")[0], 403)
        self.assertEqual(post('{"n":2}'), (200, b"2"))
        for n, code in ((0, 403), (-1, 500)):
            status, body = post(f'{{"n":{n}}}')
            self.assertEqual(status, code)
            self.assertNotIn(b"private", body)
        self.assertEqual(
            self.events.read_text().splitlines(),
            [
                "open",
                "close",
                "open",
                "resource Ada 2",
                "close",
                "open",
                "resource Ada 0",
                "close",
                "open",
                "resource Ada -1",
                "close",
            ],
        )

    def test_ambiguous_authorization(self):
        conn = HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        conn.putrequest("GET", "/")
        conn.putheader("Authorization", "test a")
        conn.putheader("Authorization", "test b")
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 400)

    def load(self):
        status, cookie, page = request(self.host, Authorization="test a")
        self.assertEqual(status, 200, page)
        self.assertIn("Ada", page)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        return {"Cookie": cookie.split(";")[0], "Authorization": "test a"}, {
            "_hug_form": "send",
            "_hug_csrf": token,
            "message": "retained",
        }

    def test_same_cookie_new_user(self):
        ada, data = self.load()
        lin = ada | {"Authorization": "test b"}
        self.assertEqual(request(self.host, data, **lin)[0], 409)
        self.assertEqual(request(self.host, data, **ada)[0], 303)
        status, _, page = request(self.host, **lin)
        self.assertEqual(status, 200)
        self.assertIn("Lin", page)
        self.assertNotIn("Ada", page)
        self.assertNotIn("retained", page)
        self.assertNotIn(data["_hug_csrf"], page)
        self.assertEqual(request(self.host, data, **ada)[0], 403)
        self.assertEqual(self.events.read_text().strip(), "Ada retained")

    def test_recheck_on_post_and_refresh(self):
        headers, data = self.load()
        table = headers | {"X-Hug-Table": "owners"}
        self.assertEqual(
            request(self.host, data | {"message": "deny"}, **headers)[0], 403
        )
        (self.root / "hidden").touch()
        self.assertEqual(request(self.host, **table)[0], 403)
        (self.root / "hidden").unlink()
        (self.root / "revoked").touch()
        for options in (table, headers):
            self.assertEqual(request(self.host, **options)[0], 403)
        self.assertEqual(request(self.host, data, **headers)[0], 403)
        self.assertFalse(self.events.exists())


ASYNC_APP = """
import asyncio
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from pathlib import Path
import hug

scope = ContextVar("scope")

def record(event):
    with Path("events").open("a") as log:
        print(event, file=log)

@contextmanager
def outer(request):
    record("open")
    try:
        yield 3
    finally:
        record("close")

@asynccontextmanager
async def transaction(request):
    token = scope.set(asyncio.current_task())
    record("enter")
    try:
        yield 2
    except PermissionError:
        if request.authorization != "suppress":
            raise
    finally:
        await asyncio.sleep(0)
        assert scope.get() is asyncio.current_task()
        scope.reset(token)
        record("exit")

async def identify(request):
    assert scope.get() is asyncio.current_task()
    await asyncio.sleep(0)
    if request.authorization != "allow":
        raise PermissionError("sensitive")
    return 1

@hug.post("/save", provide={"_outer":outer, "_transaction":transaction, "_actor":identify})
async def save(n:int, *, _outer, _transaction, _actor):
    assert scope.get() is asyncio.current_task()
    record("save")
    if n < 0:
        raise ValueError("sensitive")
    return n + _outer + _transaction + _actor
"""


class AsyncProviders(unittest.TestCase):
    def test_same_task_acquisition_denial_and_reverse_cleanup(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "app.py").write_text(ASYNC_APP)
        events = root / "events"
        host = self.enterContext(server(root, "app.py", dev=True))
        for payload in ('{"n":"bad"}', '{"n":1,"_actor":2}'):
            self.assertEqual(api_request(host, "/save", payload)[0], 400)
        self.assertFalse(events.exists())
        expected = []
        for token, n, code in [
            ("deny", 1, 403),
            ("suppress", 1, 403),
            ("allow", -1, 500),
            ("allow", 4, 200),
        ]:
            status, body = api_request(
                host, "/save", f'{{"n":{n}}}', Authorization=token
            )
            self.assertEqual(status, code, body)
            self.assertNotIn(b"sensitive", body)
            expected.extend(["open", "enter"])
            if token == "allow":
                expected.append("save")
            expected.extend(["exit", "close"])
            self.assertEqual(events.read_text().splitlines(), expected)
        self.assertEqual(body, b"10")

    def test_guide(self):
        guide = Path(__file__).resolve().parents[1] / "docs/providers.md"
        example = (
            guide.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text(example)
            with server(root, "app.py", dev=True) as host:
                self.assertEqual(
                    api_request(host, "/quote", '{"weight":10}'), (200, b"12.5")
                )
                self.assertEqual(
                    api_request(host, "/quote", '{"weight":10,"_rate":0}')[0], 400
                )
