"""Moderator-only checks. The fixtures are synthetic, with no model or reviewer."""

import json
import runpy
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

trial = runpy.run_path(str(Path(__file__).resolve().parents[1] / "trials.py"))


class Trial(unittest.TestCase):
    def test_schedule(self):
        rows = trial["schedule"](["one", "two"], 301)
        self.assertEqual(len(rows), 54)
        self.assertTrue(all(r["model"] != r["handoff"] for r in rows))
        self.assertEqual(
            len({(r["model"], r["task"], r["trial"], r["arm"]) for r in rows}), 54
        )
        with self.assertRaises(ValueError):
            trial["schedule"](["one"], 301)

    @unittest.skipUnless(
        Path(sys.executable).with_name("hug").is_file(), "requires installed Hug wheel"
    )
    def test_packets(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "kit"
        trial["kit"](root, 301)
        key = json.loads((root / "moderator.json").read_text())
        self.assertEqual(len(key), 18)
        cells = Counter((r["arm"], r["task"], r["bug"]) for r in key.values())
        self.assertEqual(len(cells), 18)
        orders = set()
        for form in root.glob("[1-6]"):
            rows = [
                key[p.name]
                for p in sorted(
                    form.iterdir(), key=lambda p: (p / "review.md").read_text()
                )
            ]
            self.assertEqual(len({r["task"] for r in rows}), 3)
            orders.add(tuple(r["arm"] for r in rows))
        self.assertEqual(len(orders), 6)
        for packet, truth in key.items():
            folder = next(root.glob("*/" + packet))
            self.assertEqual(
                trial["verify"](folder, truth["task"], truth["arm"], 5),
                not truth["bug"],
            )
            row = {
                **truth,
                "packet": packet,
                "role": truth["role"].replace(",", ", "),
                "edit_passed": True,
                "seconds": 1,
                "edit_seconds": 3,
                "confidence": 4,
                "files_touched": 1,
            }
            result = next(trial["grade"](key, [row]))
            self.assertTrue(all(result["correct"].values()))
            with self.assertRaises(ValueError):
                list(trial["grade"](key, [row, row]))

    def test_checkpoint_accounting(self):
        checkpoints = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "checkpoints.py")
        )["checkpoints"]
        schedule = {"runs": trial["schedule"](["one", "two"], 301)}
        rows = [
            {
                **run,
                "evidence": "agent",
                "edit": edit,
                "seconds": 3,
                "files_touched": 2,
                "confidence": 4,
                "passed": edit != 5,
                "uncached_input": 1,
                "cached_input": 2,
                "output": 3,
                "microdollars": 0,
            }
            for run in schedule["runs"]
            for edit in trial["PHASES"]
        ]
        report = list(checkpoints(schedule, rows))
        self.assertEqual(len(report), 72)
        for row in report:
            self.assertEqual(row["tokens"], 18)
            self.assertEqual(row["seconds"], 9)
            if row["edit"] == 5:
                self.assertEqual(row["editor"], row["handoff"])
                self.assertIsNone(row["tokens_per_pass"])
        for invalid in (rows[1:], rows + rows[:1]):
            with self.assertRaises(ValueError):
                list(checkpoints(schedule, invalid))
