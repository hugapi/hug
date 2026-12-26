"""Explicit runtime exercise. Only launch the trusted disposable board fixture."""

import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

from layout_edits import EDITS, ROOT, edit, repair

# Reuse the framework suite's installed wheel launcher and loopback client.
runtime = runpy.run_path(str(ROOT / "tests/test_runtime.py"))
server = runtime["server"]


def request(host, *args, **kwargs):
    status, cookie, content = runtime["request"](host, *args, **kwargs)
    # Keep tokens out of diagnostics, even from these short-lived fixtures.
    content = re.sub(r'name="_hug_csrf" value="[^"]+"', "", content)
    return status, cookie, content


class BoardEdits(unittest.TestCase):
    def test_maintenance_checkpoints(self):
        text = (ROOT / "examples/board/board.py").read_text(encoding="utf-8")
        for step, (old, new) in enumerate(EDITS, 1):
            text = edit(text, old, new)
            if step in (2, 5, 6, 10):
                with self.subTest(card=f"F{step}"):
                    self.exercise(text, step, "text")
        _, _, repaired = repair(text)
        with self.subTest(card="G"):
            self.exercise(repaired, 10, "message")

    def exercise(self, source, step, field):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "board.py").write_text(source, encoding="utf-8")
            with server(root, "board.py", dev=True) as host:
                status, cookie, body = runtime["request"](host)
                self.assertEqual(status, 200)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', body)[1]
                cookie = cookie.split(";", 1)[0]
                form = {"_hug_csrf": token, "_hug_form": "create_post"}
                email = "sender@example.org"
                code, _, error = request(
                    host, form | {"email": "bad", field: " "}, Cookie=cookie
                )
                self.assertEqual(code, 400)
                self.assertIn("email address", error)
                self.assertIn("whitespace", error)
                self.assertFalse((root / "board.sqlite3").exists())
                for n in range(11):
                    values = form | {"email": email, field: f"Note {n:02}\nSecond line"}
                    self.assertEqual(request(host, values, Cookie=cookie)[0], 303)
                status, _, body = request(host, Cookie=cookie)
                self.assertEqual(status, 200)
                page = body.split("<body", 1)[1].split("<script", 1)[0]
                self.assertIn(f'value="{email}"', page)
                self.assertRegex(page, rf'name="{field}" autofocus[^>]*>\n?</textarea>')
                self.assertNotIn('aria-invalid="true"', page)
                self.assertIn('data-refresh-on="create_post"', page)
                if step == 10:
                    self.assertNotIn("data-seconds=", page)
                    self.assertIn('data-page="refresh"', page)
                    self.assertLess(
                        page.index("Please use fictional data."), page.index("<form")
                    )
                else:
                    seconds = 15 if step == 6 else 30
                    self.assertIn(f'data-seconds="{seconds}"', page)
                rows = 7 if step == 10 else 5
                self.assertIn(f'<textarea rows="{rows}"', page)
                text_first = page.index(">Text</th>") < page.index(">Created</th>")
                self.assertEqual(text_first, step >= 5)
                if step >= 5:
                    self.assertIn("<h1>Dispatches</h1>", page)
                    self.assertIn(">Share</button>", page)
                self.assertEqual(page.count("Note "), 10)
                href = re.search(r'data-page="older" href="([^"]+)"', page)[1]
                status, _, older = request(host, path=unescape(href))
                self.assertEqual(status, 200)
                self.assertEqual(older.count("Note "), 1)
                self.assertIn("Note 00", older)
                self.assertNotIn(email, older)
                self.assertNotIn(email, request(host)[2])

            # A new process reads persisted posts with the independent CLI limit.
            result = subprocess.run(
                [runtime["HUG"], "run", "recent_posts"],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                check=True,
                timeout=10,
            )
            items = json.loads(result.stdout)["items"]
            self.assertEqual(len(items), 5 if step == 10 else 11)
            self.assertTrue(all(set(row) == {"text", "created"} for row in items))
