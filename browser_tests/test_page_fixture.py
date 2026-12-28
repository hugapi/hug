"""A version 2 case gets one explicit write on a disposable page."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs

from hug._browser_page_fixture import run

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
BOARD = Path(__file__).resolve().parents[1] / "examples/board/board.py"
CASE = {
    "adapters": ["browser"],
    "submit": "create_post",
    "draft": {"email": "desk@example.org", "text": "Café & tools"},
    "expect": {
        "fields": {"email": "desk@example.org", "text": ""},
        "focus": "text",
        "table": "recent_posts",
        "columns": ["created", "text"],
        "rows": [{"text": "Café & tools"}],
    },
}


class BrowserPageFixtures(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = BOARD.read_text(encoding="utf-8")

    def exercise(self, *cases, status=0):
        (self.root / "board.py").write_text(self.source, encoding="utf-8")
        (self.root / "board.home.hug.json").write_text(
            json.dumps({"version": 2, "cases": cases}), encoding="utf-8"
        )
        result = subprocess.run(
            [HUG, "test", "board.py:home", "--interfaces"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        for private in (*CASE["draft"].values(), "Traceback"):
            self.assertNotIn(private, result.stderr + result.stdout)
        self.assertFalse((self.root / "board.sqlite3").exists())
        verdict = "FAIL" if status else "PASS"
        for index in range(1, len(cases) + 1):
            self.assertIn(
                f"case {index} browser: {verdict}",
                result.stderr if status else result.stdout,
            )

    def test_each_board_submission_starts_with_a_fresh_store(self):
        self.exercise(CASE, CASE)

    def test_read_back_focus_draft_and_all_rows(self):
        amendments = [
            {"focus": "email"},
            {"fields": {"email": "", "text": ""}},
            {"rows": [{"text": "other"}]},
            {"rows": CASE["expect"]["rows"] * 2},
        ]
        self.exercise(
            *(dict(CASE, expect=CASE["expect"] | change) for change in amendments),
            status=1,
        )

    def test_wrong_form_table_fields_or_columns_cannot_dispatch(self):
        marker = self.root / "unexpected-write"
        self.source = self.source.replace(
            "posts.add(",
            f"from pathlib import Path\n    Path({str(marker)!r}).touch()\n    posts.add(",
        )
        self.exercise(
            dict(CASE, submit="another"),
            dict(CASE, expect=CASE["expect"] | {"table": "another"}),
            dict(
                CASE,
                draft={"text": "Hello"},
                expect=CASE["expect"] | {"fields": {"text": ""}},
            ),
            dict(CASE, expect=CASE["expect"] | {"columns": ["text", "created"]}),
            status=1,
        )
        self.assertFalse(marker.exists())


FORM = """<form method="post" action="/" data-hug-form="save" aria-label="Save">
<input type="hidden" name="_hug_csrf" value="demo">
<input type="hidden" name="_hug_form" value="save">
<label>Text<input type="text" name="text"></label>
<label>Express<input type="checkbox" name="express" value="true"></label>
<button type="submit">Save</button></form>
<section data-hug-table="summary" data-hug-columns="text" data-refresh-on="save">
<p>No entries yet.</p></section>"""
RESULT = (
    FORM.replace("<label>Text", "<div data-success>Saved.</div><label>Text")
    .replace('<input type="text"', '<input autofocus type="text"')
    .replace(
        "<p>No entries yet.</p>",
        '<table><thead><tr><th scope="col">Text</th></tr></thead>'
        "<tbody><tr><td>Hi</td></tr></tbody></table>",
    )
)
SAMPLE = {
    "adapters": ["browser"],
    "submit": "save",
    "draft": {"text": "Hi", "express": True},
    "expect": {
        "fields": {"text": "", "express": False},
        "focus": "text",
        "table": "summary",
        "columns": ["text"],
        "rows": [{"text": "Hi"}],
    },
}


class BrowserTransport(unittest.TestCase):
    def exercise(self, start=FORM, end=RESULT, status=303):
        self.calls = []

        def request(body):
            self.calls.append(body)
            if body is not None:
                return status, ""
            return 200, start if len(self.calls) == 1 else end

        return run(request, SAMPLE)

    def test_one_form_post_and_exactly_one_followup_read(self):
        script = "<script>document.querySelector('form').remove()</script>"
        self.assertTrue(self.exercise(start=FORM + script))
        first, body, last = self.calls
        self.assertIsNone(first)
        self.assertIsNone(last)
        self.assertEqual(
            parse_qs(body),
            {
                "_hug_csrf": ["demo"],
                "_hug_form": ["save"],
                "text": ["Hi"],
                "express": ["true"],
            },
        )

    def test_reject_before_submit_even_if_the_tree_was_approved(self):
        for old, new in [
            ('action="/"', 'action="https://example.invalid/"'),
            ('value="save"', 'value="another"'),
            ('type="text"', 'type="file"'),
            ('name="text"', 'name="other"'),
            ('data-hug-columns="text"', 'data-hug-columns="other"'),
            ('data-refresh-on="save"', ""),
        ]:
            with self.subTest(new=new):
                self.assertFalse(self.exercise(start=FORM.replace(old, new)))
                self.assertEqual(self.calls, [None])

    def test_no_retry_and_no_acceptance_of_mislabeled_columns(self):
        self.assertFalse(self.exercise(status=409))
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(self.exercise(end=RESULT.replace(">Text</th>", ">Wrong</th>")))
        self.assertEqual(len(self.calls), 3)
