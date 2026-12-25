"""Exercise saved board settings with just the installed Hug runtime."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from html import unescape
from pathlib import Path

from test_runtime import FIXTURE, request, server

GENERATOR = os.environ.get("HUG_OPTIONS_FIXTURE")
BOARD = FIXTURE.parents[1] / "board/board.py"


@unittest.skipUnless(GENERATOR, "Set HUG_OPTIONS_FIXTURE to options_fixture")
class SavedOptions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.original = BOARD.read_text(encoding="utf-8")

    def generate(self, code):
        result = subprocess.run(
            [Path(GENERATOR).resolve()],
            cwd=self.root,
            input=json.dumps({"board.py": code}),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(list(self.root.iterdir()), [])
        return result

    def test_stale_columns_produce_no_partial_form_edit(self):
        code = self.original.replace('columns=["created", "text"]', 'columns=["text"]')
        result = self.generate(code)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("columns", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_saved_options_control_feedback_refresh_and_paging(self):
        result = self.generate(self.original)
        self.assertEqual(result.returncode, 0, result.stderr)
        files = json.loads(result.stdout)
        expected = (
            self.original.replace(
                'clear_on_success=["text"]', 'clear_on_success=["email", "text"]'
            )
            .replace('focus_on_success="text"', 'focus_on_success="email"')
            .replace('columns=["created", "text"]', 'columns=["text", "created"]')
            .replace("page_size=20", "page_size=1")
            .replace("            refresh_every=30,\n", "")
        )
        self.assertEqual(files, {"board.py": expected})
        (self.root / "board.py").write_text(files["board.py"], encoding="utf-8")
        with server(self.root, "board.py", dev=True) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            session = {"Cookie": cookie.split(";")[0]}
            form = {
                "_hug_form": "create_post",
                "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
                "email": "ada@example.org",
                "text": "First note",
            }
            status, _, failed = request(host, dict(form, email="bad"), **session)
            self.assertEqual(status, 400)
            self.assertIn('value="First note"', failed)
            self.assertFalse((self.root / "board.sqlite3").exists())

            enhanced = session | {"X-Hug-Form": "create_post"}
            for note in ("First note", "Second note"):
                self.assertEqual(
                    request(host, dict(form, text=note), **enhanced)[0], 303
                )
                status, _, feedback = request(host, **enhanced)
                self.assertEqual(status, 200)
                # The enhanced response includes both the reset form and
                # the linked table. Only the table should contain the note.
                controls = re.search(r"<form\b.*?</form>", feedback, re.DOTALL)[0]
                self.assertIn("Saved.", controls)
                self.assertIn('name="email" autofocus', controls)
                self.assertIn('name="text"', controls)
                self.assertNotIn(form["email"], feedback)
                self.assertNotIn(note, controls)
                self.assertIn(f"<td>{note}</td>", feedback)

            status, _, table = request(
                host, **session, **{"X-Hug-Table": "recent_posts"}
            )
            self.assertEqual(status, 200)
            self.assertIn('data-refresh-on="create_post"', table)
            self.assertNotIn("data-seconds=", table)
            self.assertNotIn("<form", table)
            self.assertNotIn(form["email"], table)
            self.assertEqual(
                re.findall(r'<th scope="col">([^<]+)</th>', table), ["Text", "Created"]
            )
            self.assertIn("<tbody><tr><td>Second note</td>", table)
            self.assertNotIn("First note", table)
            link = unescape(re.search(r'data-page="older" href="([^"]+)"', table)[1])
            status, _, older = request(host, path=link, **session)
            self.assertEqual(status, 200)
            self.assertIn("<tbody><tr><td>First note</td>", older)
            self.assertNotIn("Second note", older)
