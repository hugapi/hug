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
        self.assertNotIn("_internal_note", snapshot)
        (self.root / f"{name}.json").write_text(snapshot, encoding="utf-8")
        return folder

    def compare(self, before, after, status=1):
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
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("Demo note", result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["review"], bool(status))
        return report

    def test_extra_provider_does_not_establish_stronger_protection(self):
        guard = """
def finance(request):
    actor = account(request)
    if ROLES[actor] != "finance":
        raise PermissionError
    return actor

"""
        prefix, handler = self.source.split('@hug.post("/approve", ')
        before = self.export(
            "before",
            prefix
            + guard
            + '@hug.post("/approve", '
            + handler.replace("account", "finance"),
        )
        after = self.export(
            "after",
            prefix
            + '@hug.post("/approve", '
            + handler.replace(
                '"_actor": account',
                '"_actor": account, "_ledger": lambda request: ledger',
            )
            .replace("*, _actor", "*, _actor, _ledger")
            .replace("ledger[", "_ledger["),
        )
        for folder, expected in [(before, 403), (after, 200)]:
            with server(folder, "app.py", dev=True) as host:
                self.assertEqual(approve(host, 1, "max")[0], expected)
        (change,) = self.compare("before", "after")["changes"]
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
        report = self.compare("before", "after", status=0)
        self.assertEqual(report["changes"], [])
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
        (change,) = self.compare("before", "typed")["changes"]
        self.assertEqual(
            (change["kind"], change["field"]), ("output_added", "internal_note")
        )
        for first, second, phrase in [
            ("before", "dynamic", "after"),
            ("dynamic", "typed", "before"),
            ("dynamic", "dynamic", "both"),
        ]:
            (change,) = self.compare(first, second)["changes"]
            self.assertEqual(change["kind"], "unknown")
            self.assertIn(phrase, change["message"])
