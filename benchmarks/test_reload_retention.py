"""Audit development replacement and resource samples without running a server."""

import gzip
import json
import random
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
with patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]):
    DRIVER = runpy.run_path(str(HERE / "reload_retention.py"))

REPORT = HERE / "results/linux-reload-retention-70157f9e.json.gz"


class ReloadRetention(unittest.TestCase):
    def test_cpu_includes_waited_workers_and_pid_reuse(self):
        # Field numbers as values after the process name.
        fields = " ".join(map(str, range(4, 23)))
        with patch.object(
            Path, "read_text", return_value=f"7 (name) with spaces) R {fields}"
        ):
            row = DRIVER["stat"](7)
            self.assertEqual(
                row,
                {
                    "pid": 7,
                    "start_ticks": 22,
                    "cpu_ticks": 29,
                    "reaped_ticks": 33,
                    "threads": 20,
                },
            )
            self.assertFalse(DRIVER["gone"](row))
            self.assertTrue(DRIVER["gone"](row | {"start_ticks": 21}))

    @unittest.skipUnless(REPORT.exists(), "archive not distributed")
    def test_replacements_and_no_edit_control(self):
        data = json.loads(gzip.decompress(REPORT.read_bytes()))
        self.assertEqual(
            data["environment"]["wheel_sha256"],
            "910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d",
        )
        rng = random.Random(315)
        pauses = [rng.randint(20, 220) for _ in range(100)]
        for name in ("shipping", "board"):
            app = data[name]
            self.assertEqual(
                app["edits"]["source_sha256"], app["control"]["source_sha256"]
            )
            for arm in ("edits", "control"):
                row = app[arm]
                self.assertTrue(row["clean_exit"])
                self.assertGreater(row["cpu_ns"], 0)
                if name == "board":
                    self.assertEqual(row["before"], row["after"])
                samples = row["checkpoints"]
                self.assertEqual(len(samples), 101)
                self.assertGreaterEqual(
                    row["quiet"]["ns"] - samples[-1]["ns"], 5_000_000_000
                )
                all_samples = samples + [row["quiet"]]
                for key, expected in (
                    ("worker", 101 if arm == "edits" else 1),
                    ("supervisor", 1),
                ):
                    ids = [DRIVER["identity"](s[key]) for s in all_samples]
                    self.assertEqual(len(set(ids)), expected)
                    self.assertEqual(ids[-2], ids[-1])
                    for s in all_samples:
                        entry = s[key]
                        self.assertGreaterEqual(entry["rss_kib"], entry["pss_kib"])
                        self.assertGreaterEqual(entry["pss_kib"], entry["private_kib"])
                        self.assertGreater(
                            min(entry["threads"], entry["fds"], entry["private_kib"]), 0
                        )
                waited = [s["supervisor"]["reaped_ticks"] for s in all_samples]
                self.assertEqual(waited, sorted(waited))
                self.assertEqual(waited[-1] > waited[0], arm == "edits")
                for i, s in enumerate(samples[1:]):
                    self.assertGreater(s["ns"], samples[i]["ns"])
                    result = s["probe"]
                    self.assertEqual(result["outcome"], "correct")
                    if arm == "edits":
                        self.assertEqual(result["expected"], i % 2 == 0)
                        self.assertEqual(result["pause_ms"], pauses[i])
                        self.assertEqual(result["observations"][-1][1], "correct")
                        self.assertTrue(
                            all(
                                status in DRIVER["RELOAD"]["TRANSIENT"]
                                for _, status in result["observations"][:-1]
                            )
                        )
                    else:
                        self.assertGreaterEqual(
                            s["ns"], app["edits"]["checkpoints"][i + 1]["ns"]
                        )
