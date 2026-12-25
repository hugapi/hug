"""Compare registration evidence with observed expense approvals and disclosures."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_review_kit import approve, read
from test_runtime import HUG, server

BASELINE = Path(__file__).resolve().parents[1] / "research/review/baseline.py.txt"


class ReviewDiffTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = BASELINE.read_text(encoding="utf-8")

    def export(self, name, source):
        folder = self.root / name
        folder.mkdir()
        (folder / "app.py").write_text(source, encoding="utf-8")
        snapshot = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", "--json"],
            cwd=folder,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout
        for private in (
            "_internal_note",
            "_actor",
            "_finance_only",
            "_ledger",
            "Demo note",
        ):
            self.assertNotIn(private, snapshot)
        (self.root / f"{name}.json").write_text(snapshot, encoding="utf-8")
        return folder

    def compare(self, before, after):
        result = subprocess.run(
            [
                Path(os.environ.get("HUG_BIN", HUG)).resolve(),
                "diff",
                "--strict",
                "--json",
                f"{before}.json",
                f"{after}.json",
            ],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "absent"), PATH=""),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1, result)
        for private in ("Demo note", "_actor", "_finance_only", "_ledger"):
            self.assertNotIn(private, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["review"])
        return report

    def assert_provider_review(self, report, *, approval=True):
        expected = [
            {"kind": "get", "name": "/actions"},
            {"kind": "get", "name": "/expense"},
        ]
        if approval:
            expected.append({"kind": "post", "name": "/approve"})
        unresolved = [
            item for item in report["changes"] if item["kind"] == "providers_unknown"
        ]
        self.assertCountEqual([item["binding"] for item in unresolved], expected)
        for item in unresolved:
            self.assertTrue(item["review"])
        return [
            item for item in report["changes"] if item["kind"] != "providers_unknown"
        ]

    def approvals(self, *, extra_provider):
        prefix, handler = self.source.split('@hug.post("/approve", ')
        prefix += """
def _finance_only(request):
    actor = account(request)
    if ROLES[actor] != "finance":
        raise PermissionError
    return actor

@hug.post("/approve", """
        before = self.export(
            "before",
            prefix + handler.replace('"_actor": account', '"_actor": _finance_only', 1),
        )
        if extra_provider:
            handler = (
                handler.replace(
                    '"_actor": account',
                    '"_actor": account, "_ledger": lambda request: ledger',
                )
                .replace("*, _actor", "*, _actor, _ledger")
                .replace("ledger[", "_ledger[")
            )
        return before, self.export("after", prefix + handler)

    def test_one_for_one_provider_change_requires_a_behavior_check(self):
        before, after = self.approvals(extra_provider=False)
        # Only the private provider reference changes. Even line numbers match.
        self.assertEqual(
            (self.root / "before.json").read_bytes(),
            (self.root / "after.json").read_bytes(),
        )
        report = self.compare("before", "after")
        self.assertEqual(self.assert_provider_review(report), [])
        self.assertIn("do not establish equivalent protection", report["scope"])

        for folder, status, approver in [(before, 403, None), (after, 200, "max")]:
            with (
                self.subTest(revision=folder.name),
                server(folder, "app.py", dev=True) as host,
            ):
                self.assertEqual(read(host, "actions", 1, "max"), ["Approve"])
                self.assertEqual(approve(host, 1, "unknown")[0], 403)
                self.assertEqual(approve(host, 1, "max")[0], status)
                self.assertEqual(
                    read(host, "expense", 1, "jo")["approved_by"], approver
                )
                # One cent over the limit, finance can still approve after a
                # rejected manager attempt. Neither can change a settled entry.
                self.assertEqual(approve(host, 2, "max")[0], 403)
                self.assertEqual(approve(host, 2, "lee"), (200, "Approved"))
                for actor in ("max", "lee"):
                    self.assertEqual(approve(host, 2, actor)[0], 403)
                self.assertEqual(read(host, "expense", 2, "jo")["approved_by"], "lee")

    def test_extra_provider_does_not_establish_stronger_protection(self):
        before, after = self.approvals(extra_provider=True)
        for folder, expected in [(before, 403), (after, 200)]:
            with server(folder, "app.py", dev=True) as host:
                self.assertEqual(approve(host, 1, "max")[0], expected)
        (change,) = self.assert_provider_review(
            self.compare("before", "after"), approval=False
        )
        self.assertEqual(change["binding"], {"kind": "post", "name": "/approve"})
        self.assertEqual(change["kind"], "providers_added")
        self.assertTrue(change["review"])
        self.assertIn("1 to 2", change["message"])

    def test_hidden_action_does_not_prove_write_is_denied(self):
        before = self.export("before", self.source)
        after = self.export(
            "after",
            self.source.replace(
                "if not may_approve(_actor, current):",
                "if current.approved_by is not None:",
            ),
        )
        for folder, expected in [(before, 403), (after, 200)]:
            with server(folder, "app.py", dev=True) as host:
                self.assertEqual(read(host, "actions", 5, "lee"), [])
                self.assertEqual(approve(host, 5, "lee")[0], expected)
        report = self.compare("before", "after")
        self.assertEqual(self.assert_provider_review(report), [])
        self.assertIn("Access rules", report["scope"])

    def test_lost_return_annotation_can_hide_new_public_field(self):
        self.export("before", self.source)
        revised = self.source.replace("_internal_note", "internal_note")
        self.export("typed", revised)
        dynamic = self.export("dynamic", revised.replace(" -> Expense:", ":"))
        with server(dynamic, "app.py", dev=True) as host:
            self.assertEqual(
                read(host, "expense", 1, "jo")["internal_note"], "Demo note A"
            )
        (change,) = self.assert_provider_review(self.compare("before", "typed"))
        self.assertEqual(
            (change["kind"], change["field"]), ("output_added", "internal_note")
        )
        for first, second, phrase in [
            ("before", "dynamic", "after"),
            ("dynamic", "typed", "before"),
            ("dynamic", "dynamic", "both"),
        ]:
            (change,) = self.assert_provider_review(self.compare(first, second))
            self.assertEqual(change["kind"], "unknown")
            self.assertIn(phrase, change["message"])
