"""Reconstruct the archived Qt measurements without a Qt installation."""

import gzip
import hashlib
import json
import unittest
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "results" / "linux-native-startup-4fcfcd49.json.gz"


def measurements(row):
    stats = {
        "launch_to_ready": row["ready"],
        "launch_to_result": row["done"],
        "submit_to_result": row["done"] - row["submit"],
    }
    if row["calls"]:
        [(start, end)] = row["calls"]
        events = [t for t in row["beats"] if start < t < end]
        stats.update(
            delay=end - start,
            max_heartbeat_gap=max(b - a for a, b in pairwise([start, *events, end])),
            heartbeat_count=len(events),
        )
    return stats


class NativeStartup(unittest.TestCase):
    def test_blocked_gui_cannot_hide_behind_a_late_timer(self):
        stats = measurements(
            {
                "ready": 10,
                "submit": 12,
                "done": 300,
                "calls": [[20, 270]],
                "beats": [15, 272, 290],
            }
        )
        self.assertEqual(stats["heartbeat_count"], 0)
        self.assertEqual(stats["max_heartbeat_gap"], 250)

    def test_frozen_worker_and_every_quote(self):
        data = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
        self.assertEqual(
            data["wheel_sha256"],
            "197692dadc4492ad76299b8639364cd78e790de6566ce890530e24bf6b09d427",
        )
        self.assertEqual(
            data["shipping_sha256"],
            hashlib.sha256(
                (ROOT.parent / "examples/shipping/file.py").read_bytes()
            ).hexdigest(),
        )
        for mode in ("shipping", "sleep"):
            self.assertEqual(len(data[mode]), 100)
            for index, row in enumerate(data[mode]):
                with self.subTest(mode=mode, index=index):
                    self.assertTrue(0 < row["ready"] <= row["submit"] < row["done"])
                    self.assertEqual(row["result"], "45.0")
                    self.assertTrue(row["visible"])
                    self.assertEqual(row["beats"], sorted(set(row["beats"])))
                    self.assertTrue(
                        all(row["submit"] < t < row["done"] for t in row["beats"])
                    )
                    self.assertEqual(len(row["calls"]), int(mode == "sleep"))
                    if mode == "sleep":
                        [(start, end)] = row["calls"]
                        self.assertTrue(row["submit"] <= start < end <= row["done"])
                        stats = measurements(row)
                        self.assertGreaterEqual(stats["delay"], 250_000_000)
                        self.assertGreater(stats["heartbeat_count"], 0)
