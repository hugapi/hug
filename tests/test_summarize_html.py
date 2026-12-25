"""Test the HTML scorecard against deterministic synthetic tickets."""

import gzip
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks/summarize_html.py"
summarize = runpy.run_path(str(SCRIPT))["summarize"]


def phase(name, kind, ms):
    count = 200 if name == "replay" else 100
    body_ns = ms * 10**6

    # Constant latency for each run, different latency across runs.
    def quantiles(value):
        return dict.fromkeys(("p50_ms", "p95_ms", "p99_ms"), value)

    data = {
        "samples": [[10**6, body_ns, "ok"] for _ in range(count)],
        "body_samples": [[body_ns, 10] for _ in range(count)],
        "outcomes": {"ok": count},
        "body_total": quantiles(ms),
        "total": quantiles(ms + 1),
        "dispatch_delay": quantiles(1),
        "duration_ns": 10**9,
        "successful_body_bytes": 10 * count,
        "rss_before_after": [100, 110],
        "cpu_ms_per_success": 0.5,
    }
    if kind == "write":
        data["phase"] = "seconds" if name == "fixed" else "warmup"
        data["audit"] = {
            "clean": True,
            "committed": count,
            "unsent": 0,
            "confirmed": count,
            "uncertain": 0,
            "confirmed_missing": 0,
            "uncertain_committed": 0,
            "duplicates": 0,
            "unexpected": 0,
        }
    else:
        data.update(client_cpu_ns=10**8, all_verified=True)
    return data


def report(kind="full", delays=(5,)):
    phases = ("warmup", "fixed") if kind == "write" else ("warmup", "fixed", "replay")
    return {
        "options": {
            "browser": True,
            "candidate": None,
            "measure": kind,
            "rate": 100,
            "warmup": 1,
            "seconds": 1,
            "repeat": len(delays),
            "connections": 4,
        },
        "provenance": {
            "versions": {"hug": "trial"},
            "environment": {"python": "test"},
            "files": {"board.py": "a" * 64},
            "runtime": {"wheel": None, "package_manifest": "e" * 64},
        },
        "preflight": {
            server: {"pages": 11, "fragments": 11, "keyboard": True, "restart": True}
            for server in ("hug", "uvicorn")
        },
        "runs": [
            {
                name: {
                    "app": app * 64,
                    "initial_database": "5" * 64,
                    "valid": True,
                    **{k: phase(k, kind, ms) for k in phases},
                }
                for name, app in [("hug", "1"), ("uvicorn", "2")]
            }
            for ms in delays
        ],
        "valid": True,
    }


def paired(delays=(5,)):
    data = report(delays=delays)
    data["options"]["matched_replay"] = True
    for index, (pair, ms) in enumerate(zip(data["runs"], delays, strict=True)):
        if index % 2:
            data["runs"][index] = dict(reversed(pair.items()))
        for name, trial in pair.items():
            order = ["live", "matched"]
            if (index % 4 in (1, 2)) == (name == "hug"):
                order.reverse()
            trial["read_order"] = order
            trial["matched"] = {"valid": True}
            for key in ("warmup", "fixed"):
                replay = trial["matched"][key] = phase(key, "full", 3)
                for arm, delay in [(trial[key], ms), (replay, 3)]:
                    arm["dispatch_to_body"] = dict.fromkeys(arm["total"], delay - 1)
    return data


def drop(data, name, *, matched=False):
    run = data["runs"][0]["hug"]
    run["valid"] = data["valid"] = False
    if matched:
        run = run["matched"]
        run["valid"] = False
    sample = run[name]
    sample["samples"][0] = sample["body_samples"][0] = None
    sample["successful_body_bytes"] -= 10
    sample["outcomes"]["ok"] -= 1
    sample["outcomes"]["dropped"] = 1
    if sample["outcomes"]["ok"] < 100:
        for key in ["total", "body_total", "dispatch_delay", "dispatch_to_body"]:
            if key in sample:
                del sample[key]["p99_ms"]
    if "audit" in sample:
        sample["audit"].update(clean=False, unsent=1, confirmed=99, committed=99)
    else:
        sample["all_verified"] = False


class Summary(unittest.TestCase):
    def test_matched_same_rate_distinct_from_double_rate(self):
        data = paired((4, 5, 7, 8))
        summary = summarize([data])
        self.assertTrue(summary["valid"])
        result = summary["workloads"]["full"]["hug"]
        self.assertTrue(result["matched"]["valid"])
        self.assertEqual(result["matched"]["fixed"]["tickets"], 400)
        self.assertEqual(result["replay"]["tickets"], 800)
        self.assertEqual(result["fixed"]["median_dispatch_to_body"]["p95_ms"], 5)
        self.assertEqual(
            result["matched"]["fixed"]["median_dispatch_to_body"]["p95_ms"], 2
        )
        self.assertNotIn("median_dispatch_to_body", result["replay"])
        self.assertEqual(result["matched"]["read_order"][1], ["matched", "live"])

    def test_failed_match_is_visible_even_when_live_and_double_rate_pass(self):
        for name in ("fixed", "warmup"):
            data = paired()
            drop(data, name, matched=True)
            summary = summarize([data])
            self.assertFalse(summary["valid"])
            page = summary["workloads"]["full"]
            self.assertTrue(page["double_rate_reads_verified"])
            self.assertFalse(page["hug"]["matched"]["valid"])
            self.assertEqual(page["hug"]["matched"][name]["dropped"], 1)
            data["runs"][0]["hug"]["matched"]["valid"] = True
            with self.assertRaises(ValueError):
                summarize([data])

    def test_same_total_bytes_on_different_tickets_is_a_failed_match(self):
        data = paired()
        trial = data["runs"][0]["hug"]
        trial["matched"]["fixed"]["body_samples"][0][1] += 1
        trial["matched"]["fixed"]["body_samples"][1][1] -= 1
        with self.assertRaises(ValueError):
            summarize([data])
        trial["matched"]["valid"] = trial["valid"] = data["valid"] = False
        self.assertFalse(summarize([data])["valid"])

    def test_reject_partial_misordered_or_mislabelled_matched_trials(self):
        for change in (
            lambda data, t: data["options"].pop("matched_replay"),
            lambda data, t: data["options"].update(measure="fragment"),
            lambda data, t: data["options"].update(connections=256),
            lambda data, t: data["options"].update(server_cpus=[1]),
            lambda data, t: data["runs"][1].update(hug=data["runs"][0]["hug"]),
            lambda data, t: data["runs"].__setitem__(
                1, dict(reversed(data["runs"][1].items()))
            ),
            lambda data, t: t.pop("matched"),
            lambda data, t: t["matched"].pop("warmup"),
            lambda data, t: t["read_order"].reverse(),
            lambda data, t: t["matched"].update(fixed=t["replay"]),
            lambda data, t: t["matched"]["warmup"].update(duration_ns=123),
            lambda data, t: t["matched"]["fixed"]["samples"].pop(),
            lambda data, t: t["matched"]["fixed"]["samples"][-1].__setitem__(
                1, 11_000_000
            ),
            lambda data, t: t["matched"]["fixed"]["dispatch_to_body"].update(
                p95_ms=1000
            ),
            lambda data, t: t["fixed"].pop("dispatch_to_body"),
            lambda data, t: t["matched"].update(valid=False),
        ):
            data = paired((4, 5))
            change(data, data["runs"][0]["hug"])
            with self.assertRaises(ValueError):
                summarize([data])

    def test_separate_medians_and_verification_cost(self):
        summary = summarize(
            [report(kind, (4, 88, 2)) for kind in ("write", "fragment", "full")]
        )
        self.assertTrue(summary["valid"])
        self.assertFalse(summary["minimum_run_lengths"])
        read = summary["workloads"]["fragment"]
        self.assertTrue(read["double_rate_reads_verified"])
        fixed = read["hug"]["fixed"]
        self.assertEqual(fixed["median_body_total"]["p95_ms"], 4)
        self.assertEqual(fixed["median_total"]["p99_ms"], 5)
        self.assertEqual(fixed["successful_body_bytes"], 3000)
        self.assertEqual(fixed["mean_bytes_per_success"], 10)
        self.assertEqual(read["uvicorn"]["replay"]["tickets"], 600)
        write = summary["workloads"]["write"]
        self.assertIsNone(write["double_rate_reads_verified"])
        self.assertEqual(write["hug"]["fixed"]["audit"]["confirmed"], 300)

    def test_dropped_tickets_and_uncertain_writes_remain_visible(self):
        data = report("write")
        drop(data, "fixed")
        sample = data["runs"][0]["hug"]["fixed"]
        sample["samples"][1] = [0, 1, "TimeoutError"]
        sample["body_samples"][1] = None
        sample["successful_body_bytes"] -= 10
        sample["outcomes"].update(ok=98, TimeoutError=1)
        sample["audit"].update(confirmed=98, uncertain=1, uncertain_committed=1)
        summary = summarize([data])
        self.assertFalse(summary["valid"])
        result = summary["workloads"]["write"]["hug"]["fixed"]
        self.assertEqual(result["dropped"], 1)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(result["audit"]["uncertain_committed"], 1)
        self.assertNotIn("p99_ms", result["median_total"])
        sample["audit"]["committed"] = 98
        with self.assertRaises(ValueError):
            summarize([data])

    def test_reject_malformed_and_mixed_evidence(self):
        for mutate in (
            lambda d: d["runs"].clear(),
            lambda d: d["preflight"]["hug"].update(restart=False),
            lambda d: d["runs"][0]["uvicorn"].update(initial_database="a" * 64),
            lambda d: d["runs"][0]["hug"]["fixed"]["body_samples"].pop(),
            lambda d: d["runs"][0]["hug"]["fixed"]["samples"][0].__setitem__(1, -1),
            lambda d: d["runs"][0]["hug"]["fixed"]["total"].update(p95_ms=7),
            lambda d: d["runs"][0]["hug"]["fixed"].update(successful_body_bytes=1),
            lambda d: d["runs"][0]["hug"].pop("replay"),
            lambda d: d["runs"][0]["hug"]["warmup"].update(all_verified=False),
        ):
            data = report()
            mutate(data)
            with self.assertRaises(ValueError):
                summarize([data])
        other = report("fragment")
        other["provenance"]["versions"]["hug"] = "different"
        for pair in [
            [report(), other],
            [report(), report()],
            [report(), report("write", (5, 6))],
        ]:
            with self.assertRaises(ValueError):
                summarize(pair)

    def test_cli_reads_gzip_and_distinguishes_failure_from_malformed(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "report.json.gz"

        def run(raw):
            path.write_bytes(gzip.compress(raw))
            return subprocess.run(
                [sys.executable, "-IB", str(SCRIPT), str(path)],
                capture_output=True,
                check=False,
                timeout=10,
            )

        data = report()
        self.assertEqual(run(json.dumps(data).encode()).returncode, 0)
        drop(data, "replay")
        result = run(json.dumps(data).encode())
        self.assertEqual(result.returncode, 1)
        self.assertFalse(
            json.loads(result.stdout)["workloads"]["full"]["double_rate_reads_verified"]
        )
        self.assertEqual(run(b'{"valid":false,"valid":true}').returncode, 2)
        self.assertEqual(run(b'{"runs":').returncode, 2)
