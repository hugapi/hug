"""Synthetic files only. Scoring never imports a model's output."""

import unittest
from pathlib import Path
from unittest.mock import patch

from patch_agent import apply
from score_maintenance import moderate, summarize


class Costs(unittest.TestCase):
    def test_failures_retries_and_zero_success(self):
        attempt = dict.fromkeys(
            (
                "input",
                "output",
                "cached",
                "tools",
                "guide",
                "files",
                "lines",
                "seconds",
            ),
            10,
        )
        attempt.update(phase="maintenance", arm="guided", attempt=0, test="fail")
        turns = [attempt, attempt | {"attempt": 1, "test": "pass"}]
        with patch(
            "score_maintenance.probe", side_effect=["pass", "CLI mismatch"]
        ) as judge:
            rows = [
                moderate(Path("study"), (f"{i}-crates-guided-3", turns))
                for i in range(2)
            ]
        judge.assert_called_with(
            (Path("study/1-crates-guided-3.1.py"), "guided", "crates", 3, False)
        )
        (group,) = summarize(rows)
        self.assertEqual(group["success_fraction"], 0.5)
        self.assertEqual(group["passes_per_model_task"], [1, 0, 0, 0])
        self.assertEqual(group["per_success"]["retry_tokens"], 40)
        self.assertEqual(group["total_tokens"], 80)
        self.assertIsNone(next(summarize(rows[1:]))["per_success"]["seconds"])
        with self.assertRaises(AssertionError):
            moderate(Path("study"), ("1-crates-guided-3", turns[:1]))

    def test_line_tool_never_evaluates_a_call(self):
        src = "first\nsecond\n"
        for call in (
            "replace_line(0, 7)",
            "replace_line(3, 2)",
            'replace_line(1, "a\\nb")',
            "exit()",
        ):
            self.assertEqual(apply(src, call)[0], src)
        self.assertEqual(
            apply(src, 'replace_line(2, "  changed")\nread_file()')[0],
            "first\n  changed\n",
        )
