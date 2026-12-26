"""Verify fixed-rate client scheduling and recompute paired shipping evidence."""

import gzip
import hashlib
import json
import os
import runpy
import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "results/linux-multi-client-c36c5871"
with (
    patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]),
    patch.dict(sys.modules, aiohttp=SimpleNamespace(), psutil=SimpleNamespace()),
):
    DRIVER = runpy.run_path(str(HERE / "multi_client.py"))
ranks = runpy.run_path(str(HERE / "test_warm_release.py"))["percentiles"]


class Driver(unittest.IsolatedAsyncioTestCase):
    async def deadlines(self, lane, lanes):
        load = DRIVER["HTTP"]["load"]
        count = 14 // lanes
        observed = []

        async def send(session, url, index, due):
            observed.append(due)
            return "ok"

        # Deliberately dispatch late to test the scheduled timestamp independent of IO.
        def clock():
            yield -1
            while len(observed) < count:
                yield 10**9 - 1
            while True:
                yield 10**9

        with patch.dict(
            load.__globals__, resources=lambda _: (0, 0), now=clock().__next__
        ):
            phase = await load(
                None,
                "",
                None,
                1,
                count,
                count,
                timed_request=send,
                start_ns=0,
                lane=lane,
                lanes=lanes,
            )
        self.assertEqual(phase["duration_ns"], 10**9)
        return observed

    async def test_interleaving_reproduces_each_single_client_deadline(self):
        times = await self.deadlines(0, 1)
        self.assertEqual(times, [i * 10**9 // 14 for i in range(14)])
        self.assertEqual(await self.deadlines(0, 2), times[::2])
        self.assertEqual(await self.deadlines(1, 2), times[1::2])

    async def test_stale_or_missing_clock_never_starts_a_split_run(self):
        load = DRIVER["HTTP"]["load"]
        with patch.dict(load.__globals__, resources=lambda _: (0, 0), now=lambda: 5):
            with self.assertRaises(ValueError):
                await load(None, "", None, 1, 1, 1, lanes=2)
            with self.assertRaises(RuntimeError):
                await load(None, "", None, 1, 1, 1, lanes=2, start_ns=5)

    def test_drops_and_failures_keep_their_ticket_numbers(self):
        left = [(0, 1, "ok"), None, (50, 1, "ok")]
        right = [(0, 0, "timeout"), (1, 2, "ok"), (1, 50, "ok")]
        summary, rows = DRIVER["combine"](
            [left, right],
            [{"duration_ns": 10**9}, {"duration_ns": 2 * 10**9}],
            0.5,
            [1, 2],
        )
        self.assertEqual(rows[::2], left)
        self.assertEqual(rows[1::2], right)
        self.assertEqual(summary["outcomes"], {"ok": 4, "dropped": 1, "timeout": 1})
        self.assertEqual(summary["successes_per_second"], 2)
        self.assertEqual(summary["total"], {"p50_ms": 3 / 10**6})
        with self.assertRaises(ValueError):
            DRIVER["combine"]([left, right[1:]], summary["clients"], 0.5, [1, 2])

    def test_invalid_split_or_overlap(self):
        valid = {
            "rate": 100,
            "connections": 2,
            "warmup": 1,
            "seconds": 2,
            "pairs": 1,
            "client_cpus": [0],
            "second_cpus": [1],
            "worker_cpus": [2],
        }
        for change in (
            {"rate": 99},
            {"connections": 1},
            {"second_cpus": [0]},
            {"worker_cpus": [1]},
        ):
            with self.assertRaises(ValueError):
                DRIVER["validate"](SimpleNamespace(**(valid | change)))


class PairedEvidence(unittest.TestCase):
    def check_phase(self, report, rows):
        self.assertEqual(
            report["outcomes"], Counter(row[2] if row else "dropped" for row in rows)
        )
        valid = [r for r in rows if r and r[2] == "ok"]
        self.assertEqual(report["dispatch_delay"], ranks(r[0] for r in valid))
        self.assertEqual(report["request"], ranks(r[1] for r in valid))
        self.assertEqual(report["total"], ranks(r[0] + r[1] for r in valid))
        self.assertEqual(
            report["late"],
            {
                "scheduled": sum(a + b > 2_000_000 for a, b, _ in valid),
                "dispatch": sum(a > 2_000_000 for a, _, _ in valid),
                "elapsed": sum(b > 2_000_000 for _, b, _ in valid),
            },
        )

    def test_paired_results(self):
        raw = os.getenv("HUG_MULTI_CLIENT_RESULTS")
        paths = [Path(raw) / "summary.json"] if raw else sorted(ARCHIVE.glob("*.json"))
        if not raw:
            self.assertEqual([p.stem for p in paths], ["12000", "13000"])
            baseline = ARCHIVE.parent / "linux-capacity-c36c5871/minute.json"
            environment = json.loads(baseline.read_bytes())["environment"]
        for path in paths:
            with self.subTest(report=path.name):
                report = json.loads(path.read_bytes())
                if not raw:
                    self.assertEqual(int(path.stem), report["options"]["rate"])
                    for key in ("wheel_sha256", "hug_sha256", "fixture_sha256"):
                        self.assertEqual(report["environment"][key], environment[key])
                self.check_report(report, path.parent if raw else None)

    def check_report(self, report, raw):
        options = report["options"]
        DRIVER["validate"](SimpleNamespace(**options))
        order = [
            f"{pair}-{n}"
            for pair in range(1, options["pairs"] + 1)
            for n in ((1, 2) if pair % 2 else (2, 1))
        ]
        runs = report["runs"]
        self.assertTrue(runs)
        self.assertEqual([r["name"] for r in runs], order[: len(runs)])
        stopped = False
        for run in runs:
            self.assertFalse(stopped)
            stopped = run["recovery"] != "ok"
            lanes = int(run["name"].split("-")[1])
            self.assertEqual(
                run["client_cpus"],
                [sorted(options[k]) for k in ("client_cpus", "second_cpus")[:lanes]],
            )
            if raw:
                blob = gzip.decompress((raw / f"{run['name']}.json.gz").read_bytes())
                self.assertEqual(
                    hashlib.sha256(blob).hexdigest(), run["samples_sha256"]
                )
                samples = json.loads(blob)
            for key, seconds in (
                ("warm", options["warmup"]),
                ("fixed", options["seconds"]),
            ):
                phase = run[key]
                count = options["rate"] * seconds
                clients = phase["clients"]
                good = phase["outcomes"].get("ok", 0)
                stopped |= good != count
                self.assertEqual(len(clients), lanes)
                self.assertEqual(
                    phase["duration_ns"], max(c["duration_ns"] for c in clients)
                )
                self.assertAlmostEqual(
                    phase["successes_per_second"], good * 1e9 / phase["duration_ns"]
                )
                outcomes = Counter()
                for i, client in enumerate(clients):
                    self.assertEqual(sum(client["outcomes"].values()), count // lanes)
                    outcomes.update(client["outcomes"])
                    self.assertGreaterEqual(client["duration_ns"], seconds * 10**9)
                    if raw:
                        self.check_phase(client, samples[key][i::lanes])
                self.assertEqual(outcomes, phase["outcomes"])
                for field, late in phase["late"].items():
                    self.assertEqual(late, sum(c["late"][field] for c in clients))
                if raw:
                    self.check_phase(phase, samples[key])
                    for i, row in enumerate(samples[key]):
                        if row is None:
                            continue
                        delay, elapsed, _ = row
                        finish = i * 10**9 // options["rate"] + delay + elapsed
                        self.assertGreaterEqual(delay, 0)
                        self.assertGreater(elapsed, 0)
                        self.assertLessEqual(finish, clients[i % lanes]["duration_ns"])
        self.assertTrue(stopped or len(runs) == len(order))
