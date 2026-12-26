"""Check the CPU oracle, deadline accounting and client limits without real timing."""

import io
import json
import os
import runpy
import sys
import unittest
from concurrent.futures import Future
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from queue import SimpleQueue
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "cpu.py"


class Clock:
    ticks = 0

    def sleep(self, seconds):
        self.ticks += round(seconds * 1e9)

    def now(self):
        return self.ticks

    def submit(self, fn, *args):
        work = Future()
        work.set_result(fn(*args))
        return work


@unittest.skipUnless(sys.platform == "linux", "Linux procfs")
class CpuBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = runpy.run_path(str(SCRIPT))

    def test_shared_environment_does_not_assume_profile_commands(self):
        environment = self.driver["PROFILE"]["environment"]
        self.assertEqual(environment()["commands"], {})
        self.assertEqual(
            environment(["profile"])["commands"],
            {"profile": ["hug", "profile", "app.py"]},
        )

    def test_independent_numeric_oracle_and_worker_identity(self):
        verify = self.driver["verify"]
        for n in [1, 17, 100, 50000]:
            answer = sum(i * i for i in range(1, n + 1))
            self.assertEqual(
                verify(200, "application/json", json.dumps([33, 0, answer]), 33, 0, n),
                "ok",
            )
        for status, mime, body, outcome in [
            (200, "application/json", "[34,0,1]", "wrong_result"),
            (200, "application/json", "[33,1,1]", "wrong_result"),
            (200, "application/json", "[33,0,2]", "wrong_result"),
            (200, "application/json", "[33,0,true]", "wrong_result"),
            (200, "application/json", "[33,0,1.0]", "wrong_result"),
            (200, "application/json", "invalid", "invalid_json"),
            (200, "text/plain", "[33,0,1]", "wrong_type"),
            (503, "application/json", '{"error":"Request did not start"}', "refused"),
            (503, "application/json", '{"error":"different"}', "http_503"),
        ]:
            with self.subTest(body=body):
                self.assertEqual(verify(status, mime, body, 33, 0, 1), outcome)

    def test_round_robin_never_redirects_a_busy_workers_tickets(self):
        slots = [SimpleQueue(), SimpleQueue()]
        slots[0].put(("client", 42))
        clock = Clock()
        seen = []

        def request(conn, pid, ticket, terms):
            seen.append((ticket, pid, clock.now()))
            clock.ticks += 100
            return "refused" if ticket == 0 else "ok"

        schedule = self.driver["schedule"]
        with patch.dict(
            schedule.__globals__, now=clock.now, time=clock, request=request
        ):
            rows, elapsed = schedule(clock, slots, 600, 100, 3)
        self.assertEqual(elapsed, 6_000_000_000)
        self.assertEqual(seen, [(i, 42, i * 10_000_000) for i in range(0, 600, 2)])
        self.assertEqual(rows[0], (0, 100, "refused"))
        self.assertEqual(rows[1::2], [(None, None, "client_drop")] * 300)
        self.assertEqual(rows[2::2], [(0, 100, "ok")] * 299)

    def test_work_not_dispatched_before_deadline_is_never_retried(self):
        slots = [SimpleQueue()]
        slots[0].put(("client", 42))
        clock = Clock()

        def request(*_):
            clock.ticks += 1_100_000_000
            return "TimeoutError"

        schedule = self.driver["schedule"]
        with patch.dict(
            schedule.__globals__, now=clock.now, time=clock, request=request
        ):
            rows, elapsed = schedule(clock, slots, 4, 4, 3)
        self.assertEqual(elapsed, 1_100_000_000)
        self.assertEqual(
            rows, [(0, elapsed, "TimeoutError")] + [(None, None, "client_late")] * 3
        )

    def test_failures_reduce_throughput_and_refusals_have_separate_timings(self):
        rows = [
            (1, 10, "ok"),
            (5, 800, "refused"),
            (None, None, "client_drop"),
            (2, 12, "ok"),
        ]
        phase = self.driver["phase"]
        with patch.dict(
            phase.__globals__,
            schedule=lambda *_: (rows, 2_000_000_000),
            resources=lambda pid: {"cpu_ticks": 1},
        ):
            report = phase(None, None, [10, 11], SimpleNamespace(rate=2, terms=10), 2)
        self.assertFalse(report["all_verified"])
        self.assertEqual(report["offered"], 4)
        self.assertEqual(report["successes_per_second"], 1)
        self.assertEqual(
            report["per_worker"], [{"ok": 1, "client_drop": 1}, {"refused": 1, "ok": 1}]
        )
        self.assertEqual(report["scheduled_to_verified_ns"], {"p50": 10, "max": 12})
        self.assertEqual(report["dispatch_to_verified_ns"], {"p50": 9, "max": 10})
        self.assertEqual(report["refusal_ns"], {"max": 800})
        self.assertEqual(report["dispatch_lag_ns"], {"p50": 2, "max": 5})

    def test_reject_invalid_controls_before_launch(self):
        for args in [
            ["--workers", "1", "1"],
            ["--workers", "3"],
            ["--connections", "3"],
            ["--terms", "0"],
            ["--rate", "0"],
            ["--server-cpus", "-1"],
            ["--measure", "--seconds", "1", "--rate", "2"],
            ["--measure", "--seconds", "600", "--rate", "10000"],
        ]:
            with (
                self.subTest(args=args),
                patch.object(sys, "argv", [str(SCRIPT), *args]),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                self.driver["main"]()
            self.assertEqual(error.exception.code, 2)

    @unittest.skipUnless(os.getenv("HUG_TEST_CPU") == "1", "opt-in loopback test")
    def test_independent_workers_preflight_load_and_recovery(self):
        args = [
            "--measure",
            "--warmup",
            "1",
            "--seconds",
            "1",
            "--rate",
            "8",
            "--terms",
            "12",
            "--repeat",
            "1",
            "--connections",
            "4",
        ]
        with (
            patch.object(sys, "argv", [str(SCRIPT), *args]),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(self.driver["main"](), 0)
        report = json.loads(output.getvalue())
        self.assertTrue(report["valid"])
        self.assertEqual([run["workers"] for run in report["runs"]], [1, 2, 4])
        for run in report["runs"]:
            count = run["workers"]
            self.assertEqual(run["recovery"], ["ok"] * count)
            for key in ["warmup", "fixed"]:
                phase = run[key]
                self.assertEqual(phase["per_worker"], [{"ok": 8 // count}] * count)
                self.assertEqual(len(phase["samples"]), 8)
                self.assertEqual(len(phase["after"]), count)
                self.assertNotIn("p99", phase["scheduled_to_verified_ns"])
