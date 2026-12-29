import runpy
from pathlib import Path
from unittest import TestCase

score = runpy.run_path(str(Path(__file__).resolve().parents[1] / "score.py"))["score"]


class Accounting(TestCase):
    def test_failures_count(self):
        row = {
            "model": "sim",
            "task": "trial",
            "arm": "guide",
            "trial": 1,
            "passed": False,
            "uncached_input": 3,
            "cached_input": 2,
            "output": 5,
            "microdollars": 0,
        }
        self.assertIsNone(score([row])[0]["tokens_per_pass"])
        self.assertEqual(
            score([row, dict(row, trial=2, passed=True)])[0]["tokens_per_pass"], 20
        )
        with self.assertRaises(ValueError):
            score([row, row])
        with self.assertRaises(ValueError):
            score([dict(row, output=-1)])
