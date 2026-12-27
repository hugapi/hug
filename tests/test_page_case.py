"""Review and validate linked page checks without executing a project."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from hug import _page_case
from test_runtime import HUG

BOARD = Path(__file__).resolve().parents[1] / "examples/board/board.py"
SAMPLE = json.loads(BOARD.with_suffix(".home.hug.json").read_text(encoding="utf-8"))


class PageReview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.marker = self.root / "executed"
        self.source = self.root / "board.py"
        self.source.write_text(
            f"from pathlib import Path\nPath({str(self.marker)!r}).touch()\n"
            + BOARD.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        self.fixture = self.root / "board.home.hug.json"
        self.fixture.write_text(json.dumps(SAMPLE), encoding="utf-8")

    def invoke(self, *args, status=2):
        result = subprocess.run(
            [HUG, "test", "board.py:home", "--interfaces", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse(self.marker.exists())
        for text in ("First note", "ada@example.org", "CANARY", "Traceback"):
            self.assertNotIn(text, result.stdout + result.stderr)
        return result

    def test_review_only_declared_state_and_reject_stale_checks(self):
        plan = json.loads(self.invoke("--plan", "--json", status=0).stdout)
        self.assertEqual(plan["version"], 2)
        self.assertFalse(plan["executed"] or plan["docs"] or plan["doctest"])
        self.assertEqual(
            plan["cases"],
            [
                {
                    "index": 1,
                    "source": "page",
                    "adapters": ["browser", "native"],
                    "expectation": "state",
                }
            ],
        )
        self.assertEqual(
            plan["native_contract"],
            {
                "transport": "flutter_session",
                "reset": "intent_only",
                "focus": "intent_only",
                "refresh": "explicit_linked_read",
                "widget_checks": False,
            },
        )
        options = ("--review", plan["revision"], "--json")
        self.invoke("--case", "1", "--adapter", "python", *options)
        for path in (self.source, self.fixture):
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            result = self.invoke("--case", "1", "--adapter", "native", *options)
            self.assertIn("changed", result.stderr)
            path.write_bytes(original)

    def test_invalid_late_case_prevents_all_execution(self):
        bad = deepcopy(SAMPLE)
        bad["cases"].append(dict(bad["cases"][0], submit="_CANARY"))
        self.fixture.write_text(json.dumps(bad), encoding="utf-8")
        self.invoke("--plan")
        self.invoke()

    def test_reject_unknown_actions_sensitive_fields_and_unsafe_values(self):
        case = SAMPLE["cases"][0]
        for change in (
            {"adapters": ["browser", "browser"]},
            {"adapters": ["http"]},
            {"submit": "authorization"},
            {"url": "/"},
            {"draft": {"password": "abc"}},
            {"draft": {"email": "real@invalid.com", "text": "hello"}},
            {"draft": {"email": "ada@example.org", "text": "../path"}},
            {"expect": dict(case["expect"], rows=[{"_email": "a"}])},
            {"expect": dict(case["expect"], columns=["text", "text"])},
            {"expect": dict(case["expect"], focus="missing")},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                _page_case.validate({"version": 2, "cases": [dict(case, **change)]})

    def test_only_cell_values_may_be_unconstrained(self):
        expected = SAMPLE["cases"][0]["expect"]
        row = {"text": "First note", "created": "2026"}
        self.assertTrue(_page_case.check(dict(expected, rows=[row]), expected))
        for rows in (
            [],
            [row, row],
            [dict(row, _email="x")],
            [dict(row, text="")],
            [{"text": "First note"}],
        ):
            self.assertFalse(_page_case.check(dict(expected, rows=rows), expected))
