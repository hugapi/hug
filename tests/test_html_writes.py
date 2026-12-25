"""Write benchmark accounting can be checked without a web server."""

import asyncio
import json
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from test_html_oracle import PAGES, reader

WRITES = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "benchmarks/html_writes.py")
)
FIELDS = {"_hug_csrf": "private", "_hug_form": "create_post"}
EMAIL, TEXT = WRITES["draft"](0, "seconds")
FORM = f"""<form data-hug-form="create_post" method="post" action="/">
<input type="hidden" name="_hug_form" value="create_post">
<input type="hidden" name="_hug_csrf" value="private">
<div data-success role="status">Saved.</div>
<label for="a">Email</label><input type="email" id="a" name="email" required value="{EMAIL}">
<label for="b">Text</label><input type="text" id="b" name="text" autofocus required value="">
<button type="submit">Create Post</button></form>"""
POST = {"text": TEXT, "created": "2026-01-01T00:10:00+00:00"}
TABLE = reader({"items": [POST, *PAGES[0][1]["items"][:-1]], "next_cursor": "185"})
HTML = f"<html><body>{FORM}{TABLE}</body></html>".encode()


class Writes(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(
            closing(sqlite3.connect(self.root / "board.sqlite3"))
        )
        self.db.execute(
            "CREATE TABLE hug_records(id INTEGER PRIMARY KEY, collection TEXT, payload TEXT)"
        )
        for i, row in enumerate(WRITES["BOARD"]["records"](), 1):
            self.add(dict(row, _email=f"author-{i}@example.invalid"))
        self.db.commit()

    def add(self, row):
        self.db.execute(
            "INSERT INTO hug_records(collection,payload) VALUES('posts',?)",
            (json.dumps(row),),
        )

    def commit(self, *indices):
        for i in indices:
            email, text = WRITES["draft"](i, "seconds")
            self.add(
                {"_email": email, "text": text, "created": "2026-01-01T00:00:00+00:00"}
            )
        self.db.commit()

    def test_feedback_is_specific_to_writer_form_and_session(self):
        check = WRITES["check_feedback"]
        self.assertEqual(check(HTML, FIELDS, EMAIL, TEXT), "ok")
        for field in [b"private", b"Saved.", b"autofocus", b'value=""', EMAIL.encode()]:
            self.assertNotEqual(
                check(HTML.replace(field, b"stale"), FIELDS, EMAIL, TEXT), "ok"
            )
        self.assertNotEqual(
            check(HTML + b"other&#64;example.invalid", FIELDS, EMAIL, TEXT), "ok"
        )

    def test_confirmation_requires_a_full_public_table(self):
        check = WRITES["check_feedback"]
        items = PAGES[0][1]["items"]
        for broken in [
            "",
            TABLE + TABLE,
            TABLE.replace("Created", "Author"),
            TABLE.replace("<td>", "<td>extra</td><td>", 1),
            reader({"items": [items[0], *items[:-1]], "next_cursor": "184"}),
            TABLE.replace("Dispatch 203", "<b>Dispatch 203</b>"),
            TABLE.replace("+00:00", "+01:00", 1),
            TABLE.replace("Dispatch 203", "other&#64;example.invalid"),
            TABLE.replace("cursor.recent_posts=185", "unknown=185"),
            TABLE.replace("cursor.recent_posts=185", "cursor.recent_posts=186"),
            reader(PAGES[0][1]),
            TABLE.replace("s0", "s1"),
            reader({"items": items[:-1], "next_cursor": "184"}),
        ]:
            body = HTML.replace(TABLE.encode(), broken.encode())
            self.assertNotEqual(check(body, FIELDS, EMAIL, TEXT), "ok")
        # Another writer may already have pushed this message off page one.
        later = [
            dict(POST, text=WRITES["draft"](i, "seconds")[1]) for i in range(20, 0, -1)
        ]
        replaced = reader({"items": later, "next_cursor": "205"})
        self.assertEqual(
            check(HTML.replace(TABLE.encode(), replaced.encode()), FIELDS, EMAIL, TEXT),
            "ok",
        )
        self.assertNotEqual(check((FORM + TABLE).encode(), FIELDS, EMAIL, TEXT), "ok")

    def test_set_equality_includes_private_pairs_and_late_commits(self):
        report = {"phase": "seconds", "samples": [[0, 1, "ok"], [0, 1, "ok"]]}
        self.commit(1, 0)
        audit = WRITES["finalize"]
        audit(report, self.root)
        self.assertTrue(report["audit"]["clean"])
        report["samples"].extend(
            [(0, 1, "ok"), (0, 1, "TimeoutError"), None, (0, 1, "slot_retired")]
        )
        audit(report, self.root)
        self.assertFalse(report["audit"]["clean"])
        self.assertEqual(report["audit"]["uncertain_committed"], 0)
        self.commit(0, 3, 5)
        audit(report, self.root)
        self.assertEqual(
            report["audit"],
            {
                "clean": False,
                "unsent": 2,
                "confirmed": 3,
                "uncertain": 1,
                "committed": 5,
                "confirmed_missing": 1,
                "uncertain_committed": 1,
                "duplicates": 1,
                "unexpected": 1,
            },
        )
        self.assertNotIn(EMAIL, json.dumps(report))
        self.db.execute("DELETE FROM hug_records WHERE id=1")
        self.db.commit()
        with self.assertRaisesRegex(RuntimeError, "Initial board"):
            audit(report, self.root)

    def test_timeout_retires_slot_without_retrying_or_following(self):
        origin = "http://127.0.0.1:9021/"
        args = SimpleNamespace(rate=2, seconds=1, connections=1)

        class Client:
            calls = 0

            def post(self, url, **kwargs):
                self.calls += 1
                raise TimeoutError

        client = Client()

        async def load(*args, timed_request):
            with self.assertRaises(TimeoutError):
                await timed_request(client, origin, 0, 0)
            next_status = await timed_request(client, origin, 1, 0)
            return {"samples": [(0, 1, "TimeoutError"), (0, 1, next_status)]}

        scheduler = {"load": load, "percentiles": lambda samples: {}}
        login = AsyncMock(return_value=({"Cookie": "private"}, FIELDS))
        run = WRITES["writes"]
        with (
            patch.object(runpy, "run_path", return_value=scheduler),
            patch.dict(run.__globals__, login=login),
        ):
            report = asyncio.run(
                run(client, origin, None, args, ["Bearer test"], self.root, "seconds")
            )
        self.assertEqual(client.calls, 1)
        self.assertEqual(report["samples"][1][2], "slot_retired")
        self.assertNotIn("private", json.dumps(report))
