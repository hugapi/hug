"""Read-only replay must preserve the workload without exposing session values."""

import os
import runpy
import unittest
from contextlib import asynccontextmanager
from importlib.util import find_spec
from types import SimpleNamespace

from test_html_oracle import BENCH, PAGES, document, reader

REPLAY = runpy.run_path(str(BENCH / "html_replay.py"))
PATHS = [("/", PAGES[0][1]), ("/?cursor.recent_posts=184", PAGES[1][1])]
ORIGIN = "http://127.0.0.1:4000/"
AUTH = "Bearer sample-member"
TOKEN = "synthetic-form-token"


class Replay(unittest.IsolatedAsyncioTestCase):
    async def capture(self, *, invalid=False):
        @asynccontextmanager
        async def get(url, *, headers, allow_redirects):
            self.assertFalse(allow_redirects)
            self.assertEqual(headers["Authorization"], AUTH)
            path = url.removeprefix(ORIGIN[:-1])
            table = reader(dict(PATHS)[path], path)
            fragment = headers.get("X-Hug-Table") == "recent_posts"
            response_headers = (
                {} if fragment else {"Set-Cookie": "session=member-cookie"}
            )

            async def read():
                if invalid or fragment:
                    return table.encode()
                return document(table).replace("test&amp;token", TOKEN).encode()

            yield SimpleNamespace(
                status=200,
                content_type="text/html",
                headers=response_headers,
                read=read,
            )

        return await REPLAY["capture"](SimpleNamespace(get=get), ORIGIN, AUTH, PATHS)

    async def test_capture_verifies_pages_and_discards_credentials(self):
        fixtures = await self.capture()
        for secret in (AUTH, "member-cookie", TOKEN):
            self.assertNotIn(secret, str(fixtures))
        with self.assertRaisesRegex(RuntimeError, "Replay capture failed"):
            await self.capture(invalid=True)
        with self.assertRaises(ValueError):
            await REPLAY["capture"](None, "https://invalid.example/", AUTH, PATHS)
        with self.assertRaises(ValueError):
            await REPLAY["capture"](None, ORIGIN, AUTH, [("//invalid.example/", {})])

    @unittest.skipUnless(
        find_spec("aiohttp") and find_spec("psutil"),
        "install HTML benchmark dependencies",
    )
    async def test_separate_process_matches_exact_query_and_header_then_exits(self):
        import aiohttp

        async with REPLAY["replay"](await self.capture(), None) as (origin, process):
            self.assertNotEqual(process.pid, os.getpid())
            async with aiohttp.ClientSession() as client:
                for path, page in PATHS:
                    url = origin[:-1] + path
                    table = reader(page, path)
                    async with client.get(url) as full:
                        self.assertEqual(full.status, 200)
                        self.assertIn("Set-Cookie", full.headers)
                        expected = document(table).replace(
                            "test&amp;token", "0" * len(TOKEN)
                        )
                        self.assertEqual(await full.read(), expected.encode())
                    async with client.get(
                        url, headers={"X-Hug-Table": "recent_posts"}
                    ) as fragment:
                        self.assertNotIn("Set-Cookie", fragment.headers)
                        self.assertEqual(await fragment.read(), table.encode())
                async with client.get(origin + "?cursor.recent_posts=9") as missing:
                    self.assertEqual(missing.status, 404)
                async with client.get(
                    origin, headers={"X-Hug-Table": "missing"}
                ) as bad:
                    self.assertEqual(bad.status, 400)
                async with client.post(origin) as write:
                    self.assertEqual(write.status, 405)
        self.assertFalse(process.is_running())
