"""No model or external endpoint needed. Only known synthetic code runs in these tests."""

import hashlib
import json
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
SCORER = runpy.run_path(str(HERE / "local_score.py"))
DRIVER = SCORER["DRIVER"]
TRIALS = SCORER["TRIALS"]


class LocalTrial(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.run_data = TRIALS["schedule"](["first", "second"], 301)[0]

    def test_equal_briefs_and_held_back_changes(self):
        guide = DRIVER["GUIDE"]
        plain = DRIVER["prompt"]({**self.run_data, "arm": "plain"}, 0, "")
        guided = DRIVER["prompt"]({**self.run_data, "arm": "guided"}, 0, "")
        self.assertEqual(guide + plain, guided)
        for card in TRIALS["CARDS"][1:]:
            self.assertNotIn(card, plain)
        handoff = DRIVER["prompt"](self.run_data, 5, "# exercise")
        self.assertIn(TRIALS["CARDS"][5], handoff)
        self.assertNotIn(TRIALS["CARDS"][6], handoff)
        self.assertNotIn(self.run_data["model"] + " model", handoff)

    def test_dedicated_models(self):
        check = DRIVER["check_server"]
        with patch.dict(
            check.__globals__, {"local_request": lambda _: {"data": [{"id": "first"}]}}
        ):
            check(None, "first")
            with self.assertRaises(ValueError):
                check(None, "second")
        query = DRIVER["request"](self.run_data, 10, "# old", 1)
        self.assertEqual(query["model"], self.run_data["handoff"])
        self.assertIn("do not apply twice", query["messages"][0]["content"])

    def test_resume_and_invalid_edit_retention(self):
        generate = DRIVER["generate"]

        def reply(answer):
            return {
                "model": self.run_data["model"],
                "choices": [
                    {
                        "message": {"content": json.dumps(answer)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 125,
                    "completion_tokens": 30,
                    "prompt_tokens_details": {"cached_tokens": 25},
                },
            }

        responses = iter(
            [
                reply({"source": "def total(): return 10", "confidence": 4}),
                reply({"changes": [["10", "11"], ["missing", "1"]], "confidence": 2}),
            ]
        )
        with patch.dict(
            generate.__globals__, {"local_request": lambda *_: next(responses)}
        ):
            for phase in (0, 0, 2):
                generate(self.root, 0, self.run_data, phase, None)
        folder = self.root / "00"
        self.assertEqual((folder / "2.txt").read_text(), (folder / "0.txt").read_text())
        record = json.loads((folder / "2.json").read_text())
        self.assertFalse(record["valid"])
        self.assertEqual(record["uncached_input"], 100)
        self.assertEqual(record["confidence"], 2)
        self.assertEqual(record["files_touched"], 0)
        self.assertEqual(
            record["source_sha256"],
            hashlib.sha256((folder / "0.txt").read_bytes()).hexdigest(),
        )

    def test_no_mixing_with_agent_evidence(self):
        checkpoint = runpy.run_path(str(HERE / "checkpoints.py"))["checkpoints"]
        plan = {"runs": [self.run_data]}
        rows = [
            {
                **self.run_data,
                "evidence": "completion",
                "edit": phase,
                "passed": phase != 5,
                "seconds": 1,
                "uncached_input": 2,
                "cached_input": 1,
                "output": 4,
                "microdollars": 0,
                "files_touched": 1,
                "confidence": None if phase == 5 else 3,
            }
            for phase in TRIALS["PHASES"]
        ]
        with self.assertRaises(ValueError):
            list(checkpoint(plan, rows))
        reports = list(checkpoint(plan, rows, evidence="completion"))
        self.assertEqual(reports[2]["confidence"], [None])
        self.assertEqual(reports[2]["tokens"], 7)
        self.assertEqual(reports[2]["passed"], 0)
        self.assertEqual(reports[2]["editor"], self.run_data["handoff"])

    @unittest.skipUnless(
        sys.platform == "linux"
        and shutil.which("bwrap")
        and Path(sys.executable).with_name("hug").is_file()
        and sys.prefix != sys.base_prefix,
        "needs bubblewrap and a disposable venv with Hug",
    )
    def test_disposable_oracle(self):
        source = self.root / "submission.txt"
        for arm in ("plain", "argparse"):
            for seeded in (True, False):
                source.write_text(TRIALS["fixture"]("book_room", arm, 5, seeded))
                self.assertEqual(
                    SCORER["isolated"](source, "book_room", arm, 5),
                    "behavior" if seeded else "pass",
                )
        for program in (
            "print('x'*2000000)",
            "from pathlib import Path\nPath('bookings.txt').mkdir()\nprint('accepted')",
        ):
            source.write_text(program)
            self.assertEqual(
                SCORER["isolated"](source, "book_room", "argparse", 5), "behavior"
            )
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_completion_pilot_is_complete(self):
        models = ["Qwen3.6-35B-A3B-Q4_K_M", "Qwen3-Coder-Next-Q4_K_M"]
        plan = {"runs": TRIALS["schedule"](models, 301)}
        records = (HERE / "evidence/local-completions.jsonl").read_text().splitlines()
        rows = list(map(json.loads, records))
        checkpoint = runpy.run_path(str(HERE / "checkpoints.py"))["checkpoints"]
        self.assertEqual(len(list(checkpoint(plan, rows, evidence="completion"))), 72)
        for row in rows:
            self.assertEqual(row["passed"], row["outcome"] == "pass")
            self.assertRegex(row["source_sha256"], "^[0-9a-f]{64}$")
            self.assertNotIn("response", row)
        for arm, counts in {
            "plain": [6, 5, 5, 2],
            "guided": [3, 2, 2, 1],
            "argparse": [6, 6, 6, 6],
        }.items():
            self.assertEqual(
                [
                    sum(
                        row["passed"]
                        for row in rows
                        if row["arm"] == arm and row["edit"] == phase
                    )
                    for phase in TRIALS["PHASES"]
                ],
                counts,
            )
