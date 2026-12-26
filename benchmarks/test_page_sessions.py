"""Audit the pinned session-budget trial offline or opt into local installed checks."""

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPORT = Path(__file__).with_name("results") / "linux-page-sessions-70157f9e.json.gz"


WHEELS = {
    "70157f9e": "910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d",
    "desktop72": "4d111ffb3d65eeab9370e93009469a65e0635c06229317b026327c47847c470f",
    "desktop75": "dfa19259654bacb0b74f9310e6e470747812b47d598c5439189bff80ff139c8e",
}


@unittest.skipUnless(REPORT.exists(), "archive absent")
class PageSessions(unittest.TestCase):
    def test_readers_and_recovery(self):
        for scenario, build, name, sessions in (
            ("page-sessions", "70157f9e", "board", True),
            ("page-sessions", "70157f9e", "blog", False),
            ("display-sessions", "70157f9e", "display", True),
            ("display-sessions", "desktop72", "display", False),
            ("cap-table", "70157f9e", "table", True),
            ("cap-table", "desktop75", "table", False),
            ("cap-display", "70157f9e", "display", True),
            ("cap-display", "desktop75", "display", False),
        ):
            path = REPORT.with_name(f"linux-{scenario}-{build}.json.gz")
            data = json.loads(gzip.decompress(path.read_bytes()))
            self.assertEqual(data["environment"]["wheel_sha256"], WHEELS[build])
            for mode in ("reuse", "discard"):
                with self.subTest(name=name, mode=mode, build=build):
                    cookies = (1 if mode == "reuse" else 512) if sessions else 0
                    self.check_run(data[name][mode], cookies)

    def check_run(self, row, cookies):
        self.assertEqual(row["reads"], 512)
        self.assertEqual(row["unique_cookies"], cookies)
        self.assertEqual(row["fresh"], 503 if cookies == 512 else 200)
        self.assertEqual(row["returning"], 200 if cookies else None)
        self.assertEqual(row["restart"], 200)
        samples = row["samples"]
        self.assertGreaterEqual(
            samples["quiet"]["ns"] - samples["512"]["ns"], 5_000_000_000
        )
        for process in ("supervisor", "worker"):
            self.assertEqual(
                len(
                    {
                        (s[process]["pid"], s[process]["start_ticks"])
                        for s in samples.values()
                    }
                ),
                1,
            )
            for s in samples.values():
                self.assertGreaterEqual(
                    s[process]["rss_kib"], s[process]["private_kib"]
                )


OLD_BYTES = REPORT.with_name("linux-page-payload-70157f9e.json")
NEW_BYTES = REPORT.with_name("linux-page-payload-desktop73.json")


TABLE_BYTES = REPORT.with_name("linux-page-payload-desktop74.json")


class PagePayload(unittest.TestCase):
    def check_display(self, data, *, table_cookie=False):
        for name in ("display", "blog"):
            page = data[name]["home"]
            self.assertEqual(page["script_bytes"], 0)
            self.assertFalse(page["script_policy"])
            self.assertFalse(page["cookie"])
        for name in ("home", "older"):
            page = data["table"][name]
            self.assertGreater(page["script_bytes"], 0)
            self.assertTrue(page["script_policy"])
            self.assertEqual(page["cookie"], table_cookie)
        for name in ("refresh", "older_refresh"):
            self.assertFalse(data["table"][name]["cookie"])

    @unittest.skipUnless(OLD_BYTES.exists() and NEW_BYTES.exists(), "archives absent")
    def test_measured_reduction(self):
        old = json.loads(OLD_BYTES.read_text())
        new = json.loads(NEW_BYTES.read_text())
        self.check_display(new, table_cookie=True)
        self.assertEqual(old["blog"], new["blog"])
        self.assertEqual(old["table"], new["table"])
        for key, delta in (
            ("response", 16621),
            ("body", 16382),
            ("script_bytes", 16344),
        ):
            self.assertEqual(
                old["display"]["home"][key] - new["display"]["home"][key], delta
            )

    @unittest.skipUnless(NEW_BYTES.exists() and TABLE_BYTES.exists(), "archives absent")
    def test_table_only_headers(self):
        before = json.loads(NEW_BYTES.read_text())
        after = json.loads(TABLE_BYTES.read_text())
        self.check_display(after)
        for name in ("home", "older"):
            original = before["table"][name]
            updated = after["table"][name]
            self.assertEqual(original["response"] - updated["response"], 133)
            self.assertEqual(original["body"], updated["body"])
        for name in ("refresh", "older_refresh"):
            self.assertEqual(before["table"][name], after["table"][name])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_PAGE_PAYLOAD") == "1", "installed Linux test"
    )
    def test_installed_documents(self):
        with tempfile.TemporaryDirectory() as root:
            report = Path(root) / "size.json"
            subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    Path(__file__).with_name("page_sessions.py"),
                    "--payload",
                    report,
                ],
                check=True,
                timeout=60,
            )
            self.check_display(json.loads(report.read_text()))
