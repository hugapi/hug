"""Synthetic rows exercise aggregation only. No participant data is used."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "research/usability"
HEADER = (KIT / "scores.csv").read_text().strip().split(",")


def card(index, task, **changes):
    return {
        "study_id": f"private-{index}",
        "cohort": "primary",
        "stack": "Hug",
        "visit": "1",
        "starting_point": "empty",
        "task": task,
        "status": "pass",
        "elapsed_s": 600 if task == "C" else 300,
        "first_result_s": "" if task == "C" else 300,
        "first_obstacle": "private-note",
        **changes,
    }


class UsabilityScores(unittest.TestCase):
    def score(self, rows, invalid=False):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "private-data.csv"
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=HEADER)
                writer.writeheader()
                writer.writerows(rows)
            original = path.read_bytes()
            result = subprocess.run(
                [sys.executable, "-I", KIT / "score.py", path],
                check=False,
                capture_output=True,
                text=True,
                cwd=folder,
            )
            self.assertEqual(path.read_bytes(), original)
            self.assertNotIn("private-", result.stdout + result.stderr)
            if invalid:
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(result.stdout)
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_no_observations_or_other_cohorts_make_no_claim(self):
        empty = {"observed": 0, "planned": 5, "threshold": "unmeasured"}
        self.assertEqual(self.score([]), empty)
        self.assertEqual(
            self.score(
                [
                    card(0, "A", check="domestic"),
                    card(1, "A", visit=2),
                    card(2, "A", stack="FastAPI"),
                    card(3, "A", cohort="comparison"),
                    card(4, "A", ai_tokens=50),
                    card(5, "C", starting_point="reference"),
                    card(6, "D"),
                ]
            ),
            empty,
        )

    def test_four_in_each_group_but_only_three_in_both(self):
        rows = [
            card(i, "A", first_result_s=301, elapsed_s=301) if i == 0 else card(i, "A")
            for i in range(5)
        ]
        rows += [card(i, "B", elapsed_s=300.01 if i == 1 else 300) for i in range(5)]
        result = self.score(rows)
        self.assertEqual(result["A"]["first_on_time"], 4)
        self.assertEqual(result["B"]["full_on_time"], 4)
        self.assertEqual(result["same_person"], 3)
        self.assertEqual(result["threshold"], "not_met")

    def test_first_result_then_later_failure_and_c_independent(self):
        rows = [card(i, "A", status="fail", first_result_s=120) for i in range(5)]
        rows += [card(i, "B", status="timeout" if i == 4 else "pass") for i in range(5)]
        rows += [card(0, "C"), card(1, "C", elapsed_s=601)]
        result = self.score(rows)
        self.assertEqual(result["A"]["full_on_time"], 0)
        self.assertEqual(result["B"]["first_on_time"], 5)
        self.assertEqual(result["same_person"], 4)
        self.assertEqual(result["threshold"], "met")
        self.assertEqual(result["C"]["full_on_time"], 1)
        self.assertEqual(result["C"]["incomplete"], 4)
        self.assertEqual(result["C"]["missing"], 3)

    def test_no_replacement_or_assisted_credit(self):
        rows = [card(i, task) for i in range(4) for task in "AB"]
        for extra in (
            [],
            [card(4, "A", first_result_s=""), card(4, "B")],
            [card(4, "A"), card(4, "B", elapsed_s="")],
            *(
                [card(4, "A"), card(4, "B", status=s)]
                for s in ("assisted", "stopped", "unverified")
            ),
        ):
            result = self.score(rows + extra)
            self.assertEqual(result["same_person"], 4)
            self.assertEqual(result["unresolved"], 1)
            self.assertEqual(result["threshold"], "unmeasured")

    def test_errors_do_not_repeat_private_cells_or_paths(self):
        for rows in (
            [card(i, "A") for i in range(6)],
            [card(0, "A")] * 2,
            [card(1, "B", study_id="")],
            [card(0, "B", status="private-invalid")],
            [card(0, "A", checks_passed=1, checks_attempted=2)],
            *(
                [card(1, "A", first_result_s=v)]
                for v in ("private-note", "nan", "inf", -1, 310)
            ),
        ):
            self.score(rows, invalid=True)
