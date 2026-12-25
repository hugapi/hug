"""Run the shared form guide directly through the installed development server."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

GUIDE = Path(__file__).resolve().parents[1] / "docs/form-sections.md"
APP = GUIDE.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
ADA = {"Authorization": "Demo Ada"}


class FormSections(unittest.TestCase):
    def start(self, source=APP):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(source, encoding="utf-8")
        self.notes = self.root / "notes.jsonl"
        self.log = self.root / "stderr"
        self.host = self.enterContext(
            server(self.root, "app.py", dev=True, stderr_path=self.log)
        )

    def load(self, path):
        status, cookie, page = request(self.host, path=path, **ADA)
        self.assertEqual(status, 200, page[:120])
        key = path[1:] + ".note"
        self.assertEqual(re.findall(r'data-hug-form="([^"]+)"', page), [key])
        self.assertEqual(re.findall(r'name="_hug_form" value="([^"]+)"', page), [key])
        self.assertIn("Save &amp; continue", page)
        self.assertNotIn("_actor", page)
        self.assertNotIn("pending review", page)
        self.assertNotIn("Demo Ada", page)
        self.assertNotIn("notes.jsonl", page)
        data = {
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "_hug_form": key,
            "item": "Saw",
            "note": "Return tomorrow",
        }
        return page, ADA | {"Cookie": cookie.split(";")[0]}, data

    def test_distinct_keys_keep_the_item_and_focus_only_the_cleared_note(self):
        self.start()
        for path, title in [
            ("/desk", "Tools &amp; repairs"),
            ("/returns", "Return notes"),
        ]:
            with self.subTest(path=path):
                page, headers, data = self.load(path)
                self.assertIn(title, page)
                self.assertEqual('data-hug-table="desk.stock"' in page, path == "/desk")
                self.assertEqual("<td>Drill</td>" in page, path == "/desk")
                self.assertEqual(request(self.host, data, path=path, **headers)[0], 303)
                status, _, saved = request(self.host, path=path, **headers)
                self.assertEqual(status, 200)
                self.assertIn('value="Saw"', saved)
                self.assertNotIn("Return tomorrow", saved)
                self.assertIn('name="note" autofocus', saved)
                self.assertNotIn('aria-invalid="true"', saved)
        records = self.notes.read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            [json.loads(record) for record in records],
            [{"staff": "Ada", "item": "Saw", "note": "Return tomorrow"}] * 2,
        )

    def test_only_the_selected_placement_accepts_this_form(self):
        self.start()
        _, headers, data = self.load("/desk")
        for path, key, expected in [
            ("/desk", "note", 409),
            ("/desk", "returns.note", 409),
            # The desk's token has no authority on a different route.
            ("/returns", "returns.note", 403),
        ]:
            with self.subTest(path=path, key=key):
                status, _, _ = request(
                    self.host, data | {"_hug_form": key}, path=path, **headers
                )
                self.assertEqual(status, expected)
        self.assertFalse(self.notes.exists())

    def test_revoke_after_render_blocks_full_and_partial_submissions_and_reads(self):
        self.start()
        _, headers, data = self.load("/desk")
        (self.root / "revoked").touch()
        for body, extra in (
            (None, {}),
            (None, {"X-Hug-Table": "desk.stock"}),
            (data, {}),
            (data, {"X-Hug-Form": "desk.note"}),
        ):
            status, _, response = request(
                self.host, body, path="/desk", **(headers | extra)
            )
            self.assertEqual(status, 403)
            for hidden in (
                "Return tomorrow",
                "Drill",
                "notes.jsonl",
                "Save &amp; continue",
            ):
                self.assertNotIn(hidden, response)
        self.assertFalse(self.notes.exists())

    def test_unguarded_placement_does_not_supply_the_actor(self):
        self.start(
            APP
            + """
@hug.page("/missing")
def missing():
    return note_form(title="No provider")
"""
        )
        self.assertEqual(request(self.host, path="/desk")[0], 403)
        self.load("/desk")  # A cached guarded plan cannot authorize another page.
        status, _, page = request(self.host, path="/missing", **ADA)
        self.assertEqual(status, 403)
        self.assertNotIn("No provider", page)
        self.assertNotIn("_hug_csrf", page)
        self.assertFalse(self.notes.exists())

    def test_invalid_actor_declaration_cannot_supply_a_fallback_identity(self):
        for params in (
            'item: str, note: str, *, _actor="fallback"',
            "_actor, /, item: str, note: str",
        ):
            with self.subTest(params=params):
                self.start(APP.replace("item: str, note: str, *, _actor: str", params))
                status, _, body = request(self.host, path="/desk", **ADA)
                self.assertEqual(status, 500)
                self.assertNotIn("fallback", body)
                self.assertNotIn("_hug_csrf", body)
                self.assertFalse(self.notes.exists())
                self.assertIn("required _actor keyword argument", self.log.read_text())
