"""Reconstruct the mixed trials offline and exercise the driver's rejection paths."""

import gzip
import json
import os
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

HERE = Path(__file__).resolve().parent
RESULTS = Path(os.getenv("HUG_MIXED_RESULTS", HERE / "results/linux-mixed-c36c5871"))
# Keep benchmarks/http.py behind the standard library during discovery.
# None of these checks needs a real client, process monitor or installed Hug.
with (
    patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]),
    patch.dict(sys.modules, aiohttp=SimpleNamespace(), psutil=SimpleNamespace()),
):
    DRIVER = runpy.run_path(str(HERE / "mixed.py"))


# Independent nearest-rank calculation used for the shipping archives.
ranks = runpy.run_path(str(HERE / "test_warm_release.py"))["percentiles"]


def overlapping_quotes(rows, rate):
    """Count client calls wholly inside a successful wait's in-flight interval."""
    intervals = []
    for i, row in enumerate(rows):
        if row and row[2] == "ok":
            start = i * 10**9 // rate + row[0]
            intervals.append((start, i % 4 == 0, start + row[1]))
    finish = total = 0
    # Process equal starts with quotes first to require strict containment.
    for _, waiting, end in sorted(intervals):
        if waiting:
            finish = max(finish, end)
        elif end < finish:
            total += 1
    return total


class MixedDriver(unittest.IsolatedAsyncioTestCase):
    def test_overlap_uses_actual_dispatch_order_and_counts_each_quote_once(self):
        # Tickets due every 1,000 ns. Ticket 0 dispatches after ticket 4.
        rows = [
            (5000, 6000, "ok"),
            (0, 100, "ok"),  # before either wait
            (3000, 5000, "ok"),  # starts with wait 0, ends after wait 4
            (2100, 100, "ok"),  # inside both
            (0, 3000, "ok"),
            (100, 5900, "ok"),  # finishes with wait 0
            (0, 100, "timeout"),
        ]
        self.assertEqual(overlapping_quotes(rows, 10**6), 1)

    def test_unsent_and_failed_tickets_do_not_shift_the_route_mix(self):
        rows = [
            None,
            (1, 2, "ok"),
            (5, 1, "wrong_value"),
            (4, 1, "ok"),
            (6, 9, "early"),
            None,
        ]
        wait = DRIVER["summarize"](rows, True)
        self.assertEqual(wait["outcomes"], {"dropped": 1, "early": 1})
        self.assertEqual(wait["scheduled"], {})
        quote = DRIVER["summarize"](rows, False)
        self.assertEqual(quote["outcomes"], {"dropped": 1, "wrong_value": 1, "ok": 2})
        # The scheduled median is computed from paired sums, not marginal ranks.
        self.assertEqual(quote["scheduled"], {"p50_ms": 3 / 1e6})

    async def test_wait_has_a_distinct_answer_and_rejects_early_success(self):
        issue = DRIVER["delayed_or_fast"]
        post = AsyncMock(side_effect=["ok", "ok", "http_503", "ok"])
        with (
            patch.dict(DRIVER["HTTP"], post=post),
            patch.dict(
                issue.__globals__, now=iter([0, 8_999_999, 0, 0, 10_000_000]).__next__
            ),
        ):
            self.assertEqual(await issue(None, "base", 0, 0), "early")
            post.assert_awaited_with(None, "base/wait", b'{"weight":10}', 12.5)
            self.assertEqual(await issue(None, "base", 1, 0), "ok")
            post.assert_awaited_with(None, "base/quote")
            self.assertEqual(await issue(None, "base", 4, 0), "http_503")
            self.assertEqual(await issue(None, "base", 8, 0), "ok")

    async def test_stream_validates_reader_sequence_and_complete_line(self):
        line = b'"1-2:' + b"x" * 8192 + b'"\n'
        read = AsyncMock(return_value=line)
        response = SimpleNamespace(status=200, content=SimpleNamespace(readline=read))
        consume = DRIVER["consume"]
        await consume(response, 1, 2)
        for status, payload in (
            (503, line),
            (200, line.replace(b"1-2", b"0-2")),
            (200, line.replace(b"1-2", b"1-3")),
            (200, line[:-1]),
            (200, b""),
        ):
            response.status = status
            read.return_value = payload
            with self.assertRaises(RuntimeError):
                await consume(response, 1, 2)


class MixedArchive(unittest.TestCase):
    def check_phase(self, phase, rate, seconds):
        rows = phase["samples"]
        self.assertEqual(len(rows), rate * seconds)
        self.assertEqual(phase["outcomes"], {"ok": len(rows)})
        self.assertGreaterEqual(phase["duration_ns"], seconds * 10**9)
        for i, (delay, elapsed, result) in enumerate(rows):
            self.assertEqual(result, "ok")
            self.assertGreaterEqual(delay, 0)
            self.assertGreaterEqual(elapsed, 1 if i % 4 else 9_000_000)
            self.assertLessEqual(
                i * 10**9 // rate + delay + elapsed, phase["duration_ns"]
            )
        self.assertAlmostEqual(
            phase["successes_per_second"], len(rows) * 1e9 / phase["duration_ns"]
        )
        for key, group in (
            ("wait", rows[::4]),
            ("quote", [row for i, row in enumerate(rows) if i % 4]),
        ):
            observed = phase[key]
            self.assertEqual(observed["outcomes"], {"ok": len(group)})
            self.assertEqual(observed["dispatch"], ranks(r[0] for r in group))
            self.assertEqual(observed["elapsed"], ranks(r[1] for r in group))
            self.assertEqual(observed["scheduled"], ranks(r[0] + r[1] for r in group))

    def test_complete_matched_pairs_and_cleanup(self):
        def read(path):
            return json.loads(gzip.decompress(path.read_bytes()))

        baseline = read(RESULTS / "1-0.json.gz")
        settings = baseline["settings"]
        env = baseline["environment"]
        self.assertTrue(set(settings["worker_cpus"]).isdisjoint(env["affinity"]))
        for key in ("hug_sha256", "wheel_sha256", "app_sha256", "fixture_sha256"):
            self.assertRegex(env[key], r"^[a-f0-9]{64}$")
        expected = {
            RESULTS / f"{pair}-{readers}.json.gz": (pair, readers)
            for pair in range(1, settings["pairs"] + 1)
            for readers in (0, 2)
        }
        self.assertEqual(set(RESULTS.glob("*.json.gz")), set(expected))
        for path, (pair, readers) in expected.items():
            with self.subTest(report=path.name):
                run = read(path)
                self.assertEqual(run["settings"], settings)
                self.assertEqual(run["environment"], env)
                self.assertEqual(run["readers"], readers)
                self.assertEqual(run["pair"], pair)
                order = [0, 2] if pair % 2 else [2, 0]
                self.assertEqual(run["position"], order.index(readers) + 1)
                self.assertGreater(
                    overlapping_quotes(run["fixed"]["samples"], settings["rate"]), 0
                )
                for phase, seconds in (
                    ("warm", settings["warmup"]),
                    ("fixed", settings["seconds"]),
                    ("recovery", 1),
                ):
                    self.check_phase(run[phase], settings["rate"], seconds)
                self.assertEqual(len(run["lines"]), readers)
                self.assertEqual(len(run["disconnect_ns"]), readers)
                self.assertTrue(all(n >= settings["seconds"] * 3 for n in run["lines"]))
                self.assertTrue(
                    all(0 < ns < 5_000_000_000 for ns in run["disconnect_ns"])
                )
                timestamps, rss = zip(*run["memory"], strict=True)
                self.assertEqual(timestamps, tuple(sorted(set(timestamps))))
                self.assertGreater(min(*rss, run["final_rss"]), 0)
