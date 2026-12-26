"""Synthetic trial records test scoring boundaries. No participant results."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "research/trials"
HEAD = 'id="private-id"\nstack="designer"\nmode="unaided"\nstart="first"\n'
BUILD = """[build]
status="pass"
checks=["validation","submit","restart","privacy","paging","draft","retry"]
interface_s=50
post_s=100
elapsed_s=300
"""
PROVIDER = (
    HEAD
    + "python_s=60\ninstall_s=60\n"
    + BUILD
    + """
[deployment]
kind="provider"
status="pass"
checks=["approved","access","restart","cleanup"]
account_s=120
configure_s=120
deploy_s=180
verify_s=60
total_s=900
"""
)


class TrialScores(unittest.TestCase):
    def score(self, *records, invalid=False):
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for i, text in enumerate(records):
                path = Path(directory) / f"private-{i}.toml"
                path.write_bytes(text.encode())
                files.append(path)
            result = subprocess.run(
                [sys.executable, "-IB", KIT / "score.py", *files],
                cwd=directory,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            self.assertEqual([p.read_bytes().decode() for p in files], list(records))
            self.assertNotIn("private-", result.stdout + result.stderr)
            if invalid:
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_empty_and_unverified_do_not_pass(self):
        self.assertEqual(self.score(), [])
        template = (KIT / "record.toml").read_text()
        record = HEAD + "[build]" + template.split("[build]", 1)[1]
        (report,) = self.score(record)
        self.assertIsNone(report["build"]["within_5_min"])
        self.assertNotIn("within_15_min", report["deployment"])

    def test_native_web_and_earlier_records_stay_separate(self):
        native = HEAD + 'backend="native"\n' + BUILD
        web = HEAD + 'backend="web"\n' + BUILD.replace("=300", "=315")
        legacy = HEAD + '[build]\nstatus="stopped"'
        reports = self.score(
            native, web, legacy, web.replace("private-id", "private-b")
        )
        self.assertEqual(len(reports), 3)
        self.assertEqual(
            {
                row["backend"]: (row["attempts"], row["build"]["within_5_min"])
                for row in reports
            },
            {"native": (1, 1), "web": (2, 0), "unspecified": (1, None)},
        )
        self.score(native, native, invalid=True)

    def test_partial_milestones_and_grouping(self):
        incomplete = (
            HEAD.replace("private-id", "private-b")
            + '[build]\nstatus="timeout"\ninterface_s=40'
        )
        rows = self.score(
            HEAD + BUILD,
            incomplete,
            HEAD.replace("designer", "hug") + BUILD,
            HEAD.replace("first", "repeat") + BUILD,
            HEAD.replace("unaided", "human_ai") + "ai_tokens=300\n" + BUILD,
            HEAD.replace("unaided", "scripted") + BUILD,
        )
        self.assertEqual(len(rows), 5)
        (build,) = [r["build"] for r in rows if r["attempts"] == 2]
        self.assertEqual(build["within_5_min"], 1)
        self.assertEqual(build["confirmed"]["privacy"], 1)
        self.assertEqual(build["statuses"], {"timeout": 1, "pass": 1})
        self.assertEqual(build["milestones"]["interface_s"], {"n": 2, "median": 45})
        self.assertEqual(build["milestones"]["post_s"]["n"], 1)

    def test_checkpoint_cost_review_and_repair(self):
        (report,) = self.score(
            HEAD
            + BUILD
            + """
[edit5]
status="pass"
elapsed_s=35
cumulative_s=115
code_lines=42
config_lines=2
concepts=3
decisions=4
failures=1
review_s=60
correct=3
missed_critical=true
[repair1]
status="pass"
diagnose_s=60
change_s=30
verify_s=15
"""
        )
        self.assertEqual(report["edit5"]["critical_misses"], 1)
        self.assertEqual(report["edit5"]["completed"]["config_lines"]["median"], 2)
        self.assertEqual(report["repair1"]["completed"]["elapsed_s"]["median"], 105)
        self.assertEqual(report["edit10"]["statuses"], {"missing": 1})

    def test_deployment_includes_setup_and_excludes_proxy(self):
        (actual,) = self.score(PROVIDER)
        self.assertEqual(actual["deployment"]["within_15_min"], 1)
        (late,) = self.score(PROVIDER.replace("=300", "=301").replace("=900", "=901"))
        self.assertEqual(late["deployment"]["within_15_min"], 0)
        self.assertEqual(late["build"]["within_5_min"], 0)
        (proxy,) = self.score(PROVIDER.replace("provider", "proxy"))
        self.assertNotIn("within_15_min", proxy["deployment"])

    def test_invalid_records_are_private_and_fail_closed(self):
        self.score(HEAD + BUILD, HEAD + BUILD, invalid=True)
        for index, bad in enumerate(
            (
                HEAD + BUILD.replace('"privacy",', ""),
                HEAD + BUILD.replace("=100", "=49"),
                HEAD + BUILD.replace("=100", "=inf"),
                HEAD + BUILD.replace("=300", "=-1"),
                HEAD + "ai_tokens=2\n" + BUILD,
                HEAD + 'backend="private-note"\n' + BUILD,
                HEAD.replace("designer", "hug") + 'backend="native"\n' + BUILD,
                HEAD.replace("first", "reference") + BUILD,
                PROVIDER.replace("=900", "=899"),
                PROVIDER.replace('"access",', ""),
                HEAD + BUILD + 'unrelated="private-note"',
                HEAD + BUILD + "decisions=true",
                HEAD
                + BUILD
                + '[edit2]\nstatus="pass"\nelapsed_s=101\ncumulative_s=100',
                HEAD + BUILD + "correct=4\nmissed_critical=true\nreview_s=5",
                HEAD + BUILD + '[repair2]\nstatus="pass"\nchange_s=10',
                "private-malformed",
            )
        ):
            with self.subTest(case=index):
                self.score(bad, invalid=True)
