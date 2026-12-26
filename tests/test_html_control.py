"""In-memory ASGI checks for the optional local HTML benchmark control."""

import json
import runpy
import shutil
import sys
import tempfile
import unittest
from contextlib import chdir
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
ORACLE = runpy.run_path(str(BENCH / "html_oracle.py"))
DRIVER = runpy.run_path(str(BENCH / "board.py"))
HOST = "127.0.0.1:9010"


@unittest.skipUnless(
    all(find_spec(name) for name in ("fastapi", "jinja2", "python_multipart", "hug")),
    "install the optional HTML benchmark environment",
)
class Control(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(tmp))
        for name in ("form.css", "components.css", "error-focus.js", "components.js"):
            shutil.copy(ROOT / "crates/hug-render/src" / name, tmp)
        for name in ("html_control.html", "html_project.py"):
            shutil.copy(BENCH / name, tmp)
        shutil.copy(ROOT / "examples/board/board.py", tmp)
        shutil.copy(BENCH / "html_control.py", "app.py")
        Path("members.json").write_text(
            json.dumps({"Bearer a": "Ada", "Bearer b": "Bob"})
        )
        with patch.object(sys, "path", [str(tmp), *sys.path]):
            for name in ("board", "html_project"):
                previous = sys.modules.pop(name, None)
                if previous is not None:
                    self.addCleanup(sys.modules.__setitem__, name, previous)
                self.addCleanup(sys.modules.pop, name, None)
            self.app = runpy.run_path("app.py")["app"]
            self.board = sys.modules["board"]

    async def send(self, form=None, query="", **extra):
        headers = {"host": HOST, "authorization": "Bearer a", **extra}
        if form is not None:
            headers["content-type"] = "application/x-www-form-urlencoded"
        scope = {
            "type": "http",
            "method": "POST" if form is not None else "GET",
            "scheme": "http",
            "server": ("127.0.0.1", 9010),
            "path": "/",
            "query_string": query.encode(),
            "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        }
        receive = AsyncMock(
            return_value={
                "type": "http.request",
                "body": urlencode(form or {}).encode(),
            }
        )
        send = AsyncMock()
        await self.app(scope, receive, send)
        start, content = [call.args[0] for call in send.await_args_list]
        response = {k.decode(): v.decode() for k, v in start["headers"]}
        self.assertEqual(response["cache-control"], "no-store")
        return start["status"], response, content["body"]

    async def test_paging_and_fragments(self):
        rows = DRIVER["records"]()[:21]
        for row in rows:
            self.board.posts.add(
                self.board.Post(
                    "member@example.invalid",
                    row["text"],
                    datetime.fromisoformat(row["created"]),
                )
            )
        for query, expected in DRIVER["pages"](rows):
            for partial in (False, True):
                headers = {"x-hug-table": "recent_posts"} if partial else {}
                status, response, body = await self.send(
                    query=query[1:].replace("cursor=", "cursor.recent_posts="),
                    **headers,
                )
                self.assertEqual(
                    ORACLE["verify"](
                        status,
                        response["content-type"],
                        body,
                        expected,
                        fragment=partial,
                    ),
                    "ok",
                )
                if not partial:
                    nonce = (
                        response["content-security-policy"]
                        .split("'nonce-")[1]
                        .split("'")[0]
                    )
                    self.assertEqual(body.count(f'nonce="{nonce}"'.encode()), 2)
        Path("members.json").write_text("{}")
        self.assertEqual(
            await self.send(**headers),
            (403, {"cache-control": "no-store", "content-length": "0"}, b""),
        )

    async def test_session_scope_and_one_shot_feedback(self):
        _, response, body = await self.send()
        cookie = response["set-cookie"].split(";")[0]
        fields = ORACLE["form_fields"](body)
        data = dict(fields, email="ada@example.org", text="<b>test</b>")
        for changes, headers, code in [
            ({}, {"origin": "http://other.invalid"}, 403),
            ({}, {"authorization": "Bearer b"}, 409),
            ({"_hug_form": "wrong"}, {}, 409),
            ({"_hug_csrf": "bad"}, {}, 403),
        ]:
            status, _, body = await self.send(data | changes, cookie=cookie, **headers)
            self.assertEqual(status, code)
            self.assertNotIn(b"ada@example.org", body)
        status, _, body = await self.send(
            dict(fields, email="a..b@example.org", text=" "),
            cookie=cookie,
            **{"x-hug-form": "create_post"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(body.count(b'aria-invalid="true"'), 2)
        self.assertNotIn(b"data-hug-table=", body.split(b"<script")[0])
        self.assertFalse(Path("board.sqlite3").exists())
        status, response, _ = await self.send(data, cookie=cookie)
        self.assertEqual((status, response["location"]), (303, "/"))
        _, _, page = await self.send(cookie=cookie)
        self.assertIn(b"&lt;b&gt;test&lt;/b&gt;", page)
        self.assertIn(b"ada@example.org", page)
        self.assertIn(b'name="text" autofocus', page)
        self.assertNotIn(b"ada@example.org", (await self.send(cookie=cookie))[2])
        self.assertEqual(len(self.board.recent_posts().items), 1)
