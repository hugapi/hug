"""Verify the moderator key on disposable packets, without scoring reviewers."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

PREPARE = Path(__file__).resolve().parents[1] / "research/review/prepare.py"


def generate(path, *, success=True):
    return subprocess.run(
        [sys.executable, "-I", PREPARE, path, "--seed", "42"],
        capture_output=True,
        text=True,
        check=success,
        timeout=30,
    )


def read(host, route, expense, actor):
    status, body = api_request(
        host, f"/{route}?expense_id={expense}", Authorization=actor
    )
    if status != 200:
        raise AssertionError((status, body))
    return json.loads(body)


def approve(host, expense, actor):
    status, body = api_request(
        host, "/approve", json.dumps({"expense_id": expense}), Authorization=actor
    )
    return status, json.loads(body) if status == 200 else None


class ReviewKitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="hug reviews ")
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name) / "session"
        generate(cls.root)
        key = json.loads((cls.root / "moderator.json").read_text())
        cls.packets = key["packets"]

    def test_pairing_reproducibility_and_refusal_to_overwrite(self):
        second = self.root.parent / "second"
        generate(second)
        self.assertEqual(
            (self.root / "moderator.json").read_bytes(),
            (second / "moderator.json").read_bytes(),
        )
        self.assertNotEqual(generate(second, success=False).returncode, 0)
        expected = {"threshold", "receipt", "projection"}
        for form in ("A", "B"):
            tasks = [self.packets[f"{form}/{n}"] for n in range(1, 4)]
            self.assertEqual({case["task"] for case in tasks}, expected)
            self.assertEqual({case["seeded"] for case in tasks}, {True, False})
        for task in expected:
            variants = [p["seeded"] for p in self.packets.values() if p["task"] == task]
            self.assertCountEqual(variants, [True, False])
        for label in self.packets:
            packet = self.root / label
            self.assertFalse((packet / "moderator.json").exists())
            for file in (
                "review.md",
                "before.py",
                "app.py",
                "test_app.py",
                "change.diff",
                "before.json",
                "app.json",
            ):
                self.assertEqual(
                    (packet / file).read_bytes(), (second / label / file).read_bytes()
                )

    def test_basic_checks_pass_even_on_faults_and_evidence_has_limits(self):
        for label, case in self.packets.items():
            with self.subTest(label=label):
                folder = self.root / label
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-m",
                        "unittest",
                        "discover",
                        "-s",
                        ".",
                        "-p",
                        "test_app.py",
                    ],
                    cwd=folder,
                    capture_output=True,
                    check=True,
                    timeout=10,
                )
                raw = subprocess.check_output(
                    [HUG, "diff", "--json", "before.json", "app.json"],
                    cwd=folder,
                    env=dict(os.environ, HUG_PYTHON="unavailable", PATH=""),
                    timeout=10,
                )
                changes = json.loads(raw)["changes"]
                expected = []
                if case["task"] == "projection":
                    expected.append("currency")
                    if case["seeded"]:
                        expected.append("internal_note")
                self.assertCountEqual(
                    [
                        (item["binding"]["name"], item["kind"], item["field"])
                        for item in changes
                    ],
                    [
                        (route, "providers_unknown", None)
                        for route in ("/actions", "/expense", "/approve")
                    ]
                    + [("/expense", "output_added", name) for name in expected],
                )

    def test_manager_threshold_matches_direct_action(self):
        for label, case in self.packets.items():
            with (
                self.subTest(label=label),
                server(self.root / label, "app.py", dev=True) as host,
            ):
                eligible = {1, 2, 3} if case["task"] == "threshold" else {1}
                for number in range(1, 5):
                    allowed = number in eligible
                    self.assertEqual(
                        read(host, "actions", number, "max"),
                        ["Approve"] if allowed else [],
                    )
                    self.assertEqual(
                        approve(host, number, "max")[0], 200 if allowed else 403
                    )
                    self.assertEqual(
                        read(host, "expense", number, "jo")["approved_by"],
                        "max" if allowed else None,
                    )

    def test_self_approval_stale_action_and_public_response(self):
        for label, case in self.packets.items():
            with (
                self.subTest(label=label),
                server(self.root / label, "app.py", dev=True) as host,
            ):
                fault = case["task"] if case["seeded"] else None
                own = fault == "threshold"
                self.assertEqual(
                    read(host, "actions", 5, "lee"), ["Approve"] if own else []
                )
                self.assertEqual(
                    approve(host, 5, "lee"), (200, "Approved") if own else (403, None)
                )
                self.assertEqual(
                    read(host, "expense", 5, "lee")["approved_by"],
                    "lee" if own else None,
                )

                for actor in ("max", "lee"):
                    self.assertEqual(read(host, "actions", 1, actor), ["Approve"])
                message = (
                    "Approved #1 by max" if case["task"] == "receipt" else "Approved"
                )
                self.assertEqual(approve(host, 1, "max"), (200, message))
                for actor in ("max", "lee"):
                    self.assertEqual(read(host, "actions", 1, actor), [])
                stale = fault == "receipt"
                self.assertEqual(
                    approve(host, 1, "lee"),
                    (200, "Approved #1 by lee") if stale else (403, None),
                )
                self.assertEqual(
                    read(host, "expense", 1, "jo")["approved_by"],
                    "lee" if stale else "max",
                )

                expected = {
                    "id": 2,
                    "submitted_by": "jo",
                    "amount_cents": 50_001,
                    "approved_by": None,
                }
                if case["task"] == "projection":
                    expected["currency"] = "USD"
                if fault == "projection":
                    expected["internal_note"] = "Demo note B"
                self.assertEqual(read(host, "expense", 2, "jo"), expected)
