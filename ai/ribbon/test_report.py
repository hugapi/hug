"""Offline score checks. Synthetic rows exercise arithmetic only."""

import tempfile
import unittest
from pathlib import Path

from report import cell, load


class Costs(unittest.TestCase):
    def test_failures_stay_in_numerator(self):
        row = {
            "result": "cli error",
            "input": 90,
            "output": 10,
            "guide": 20,
            "files": 1,
            "lines": 4,
            "seconds": 1,
            "judge_seconds": 2,
        }
        self.assertEqual(cell([row])[5], "—")
        self.assertEqual(cell([row, {**row, "result": "pass"}])[5], "200.0")

    def test_detect_duplicate_even_at_expected_size(self):
        path = Path(__file__).with_name("runs.jsonl")
        records = path.read_text().splitlines()
        self.assertEqual(len(load(path)), 141)
        with tempfile.TemporaryDirectory() as folder:
            altered = Path(folder) / "duplicate"
            altered.write_text("\n".join(records[:-1] + records[:1]))
            with self.assertRaises(AssertionError):
                load(altered)


if __name__ == "__main__":
    unittest.main()
