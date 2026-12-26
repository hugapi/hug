"""Reconstruct the archived Qt measurements without a Qt installation."""

import gzip
import hashlib
import json
import runpy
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


class NativeDefault(unittest.TestCase):
    def setUp(self):
        driver = runpy.run_path(str(ROOT / "native_default.py"))
        self.summary = driver["summary"]
        self.data = json.loads(driver["ARCHIVE"].read_bytes())

    def test_recompute_matched_pairs_and_idle_checkpoints(self):
        self.assertEqual(
            self.data["wheel"],
            {
                "a9ac8a21": "d6255f74b53e1d2331bfe5ff63a629a94848001b584e0264b9784ba0e0d4e91b",
                "36f9d8ac": "98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f",
            },
        )
        tables = self.summary(self.data)
        self.assertEqual(
            tables["paired_ready_delta_ms"], {"default": -1.375, "native": 0.3445}
        )
        latest = tables["36f9d8ac"]
        self.assertEqual(
            latest["ready_result_cpu_ms_p50_p95"]["default"],
            [[112.6445, 118.206], [114.6755, 120.245], [129.06, 134.286]],
        )
        self.assertEqual(latest["median_rss_pss_KiB"][-1], [77756, 62251])
        self.assertEqual(latest["rss_growth_100_to_2000_KiB"], [20, 24, 8])

    def test_missing_checkpoint_does_not_shift_medians(self):
        self.data["memory"]["36f9d8ac"][1].pop(2)
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.summary(self.data)

    def test_zero_cpu_is_not_a_successful_measurement(self):
        self.data["samples"]["a9ac8a21"]["native"][0][-1] = 0
        with self.assertRaisesRegex(ValueError, "complete launches"):
            self.summary(self.data)
