"""Check installed page fixtures through the installed Flutter session bridge."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from test_runtime import HUG

BOARD = Path(__file__).resolve().parents[1] / "examples/board/board.py"
SAMPLE = json.loads(BOARD.with_suffix(".home.hug.json").read_text(encoding="utf-8"))
CASE = dict(SAMPLE["cases"][0], adapters=["native"])


@unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
class NativePageFixtures(unittest.TestCase):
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
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        for text in (*CASE["draft"].values(), "Traceback"):
            self.assertNotIn(text, result.stderr + result.stdout)
        self.assertFalse((self.root / "board.sqlite3").exists())
        return result

    def test_each_case_gets_one_new_row_and_a_fresh_project(self):
        result = self.exercise(CASE, CASE)
        for number in (1, 2):
            self.assertIn(f"case {number} native: PASS", result.stdout)

    def test_typed_controls_keep_the_actual_draft(self):
        self.source = (
            self.source.replace(
                "def create_post(\n",
                "def create_post(\n    count: int, rate: float,\n",
            )
            .replace(
                '    """Share a message."""',
                "    if notify is not True or count != 3 or rate != 1.25: raise ValueError",
            )
            .replace("hug.NonEmpty()],", "hug.NonEmpty()],\n    notify: bool = False,")
        )
        case = deepcopy(CASE)
        for values in (case["draft"], case["expect"]["fields"]):
            values.update(count="03", rate="1.250", notify=True)
        case["draft"]["text"] = "Café & tools"
        case["expect"]["rows"] = [{"text": "Café & tools"}]
        result = self.exercise(case)
        self.assertIn("case 1 native: PASS", result.stdout)

    def test_missing_link_or_mismatched_targets_never_submit(self):
        marker = self.root / "unexpected-submit"
        self.source = self.source.replace(
            "posts.add(",
            f"from pathlib import Path\n    Path({str(marker)!r}).touch()\n    posts.add(",
        )
        wrong_table = deepcopy(CASE)
        wrong_table["expect"]["table"] = "another"
        stale = deepcopy(CASE)
        stale["draft"]["extra"] = "unexpected"
        stale["expect"]["fields"]["extra"] = "unexpected"
        cases = (dict(CASE, submit="another"), wrong_table, stale)
        result = self.exercise(*cases, status=1)
        for number in range(1, len(cases) + 1):
            self.assertIn(f"case {number} native: FAIL", result.stderr)
        original = self.source
        self.source = original.replace(
            "def create_post(", "def create_post(share: bool,"
        )
        required_choice = deepcopy(CASE)
        required_choice["draft"]["share"] = True
        required_choice["expect"]["fields"]["share"] = True
        self.exercise(required_choice, status=1)
        self.source = original.replace("refresh_on=composer.success,", "")
        self.exercise(CASE, status=1)
        self.assertFalse(marker.exists())

    def test_checks_retention_focus_full_row_count_and_ordered_columns(self):
        cases = []
        for change in (
            {"fields": {"email": "", "text": ""}},
            {"focus": "email"},
            {"rows": [{"text": "different"}]},
            {"rows": CASE["expect"]["rows"] * 2},
            {"columns": ["text", "created"]},
        ):
            cases.append(dict(CASE, expect={**CASE["expect"], **change}))
        result = self.exercise(*cases, status=1)
        for number in range(1, len(cases) + 1):
            self.assertIn(f"case {number} native: FAIL", result.stderr)

    def test_protected_page_never_identifies_reads_or_writes(self):
        marker = self.root / "denied"
        self.source = f"""
import hug
from pathlib import Path

def identify(request):
    Path({str(marker)!r}).touch()
    return "someone"

@hug.page("/", provide={{"_actor": identify}})
def home(*, _actor):
    Path({str(marker)!r}).touch()
    raise AssertionError
"""
        self.exercise(CASE, status=1)
        self.assertFalse(marker.exists())

    def test_failed_refresh_cannot_pass_from_an_initially_matching_row(self):
        marker = self.root / "calls"
        self.source = f"""
from pathlib import Path
import hug

calls = Path({str(marker)!r})

def create_post(email: str, text: str):
    with calls.open('a') as out:
        out.write('W')

def recent_posts():
    with calls.open('a') as out:
        out.write('R')
    if 'W' in calls.read_text():
        raise ValueError('Cannot refresh.')
    return [{{'created': 'Today', 'text': {CASE["draft"]["text"]!r}}}]

@hug.page('/')
def home():
    form = hug.form(create_post, clear_on_success=['text'], focus_on_success='text')
    return hug.column(form, hug.table(recent_posts, columns=['created', 'text'], refresh_on=form.success))
"""
        result = self.exercise(CASE, status=1)
        self.assertIn("case 1 native: FAIL", result.stderr)
        self.assertEqual(marker.read_text(), "RWR")
