"""Verify both installations' HTTP traces without an installed Hug or a server."""

import gzip
import json
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
# Avoid benchmarks/http.py shadowing http.client during unittest discovery.
with patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]):
    DRIVER = runpy.run_path(str(HERE / "storage_http.py"))
verify = DRIVER["verify"]


class StorageHTTP(unittest.TestCase):
    def setUp(self):
        archive = HERE / "results/linux-storage-http.json.gz"
        self.report = json.loads(gzip.decompress(archive.read_bytes()))
        self.runs = self.report["runs"]

    def test_alternating_installations_and_all_outcomes(self):
        self.assertEqual(
            [r["advisory"] for r in self.runs], [False, True, True, False] * 2
        )
        for key in ("wheel", "fixture", "binary", "unmodified"):
            self.assertEqual(len({run[key] for run in self.runs}), 1)
        self.assertEqual(len({run["package"] for run in self.runs}), 2)
        self.assertEqual(len({run["store"] for run in self.runs}), 2)
        for run in self.runs:
            self.assertEqual(run["store"] != DRIVER["SOURCE"], run["advisory"])
            self.assertTrue(all(t > 0 for t in [*run["serial"], run["replay"]]))
            for burst in run["bursts"]:
                self.assertTrue(
                    all(
                        issued < 0 < received for _, issued, received in burst["writes"]
                    )
                )
            for route in run["routes"].values():
                queued = route["stages"].get("queue_wait", {}).get("n", 0)
                # Some reads obtained a slot while still waiting.
                self.assertLessEqual(route["queue_expired"], queued)
                self.assertLessEqual(queued, route["requests"])
                self.assertEqual(route["queue_expired"], route["refused"])
            verify(run)

    def test_refused_write_cannot_replace_an_issued_ticket(self):
        result = self.runs[0]
        result["storage"]["tickets"][0] = -1
        with self.assertRaisesRegex(ValueError, "persisted"):
            verify(result)

    def test_replay_cannot_append_twice(self):
        result = self.runs[0]
        result["audit"]["committed"].append(16)
        with self.assertRaisesRegex(ValueError, "issued"):
            verify(result)

    def test_reader_snapshot_must_follow_commit_order(self):
        result = self.runs[0]
        served = next(row for row in result["bursts"][0]["reads"] if row[2] is not None)
        served[2][0] = served[2][1]
        with self.assertRaisesRegex(ValueError, "prefix"):
            verify(result)

    def test_profile_must_match_issued_post_count(self):
        result = self.runs[0]
        result["routes"]["/write"]["stages"]["callback"]["n"] -= 1
        with self.assertRaisesRegex(ValueError, "profile"):
            verify(result)


if __name__ == "__main__":
    unittest.main()
