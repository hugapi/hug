"""Replay older registration evidence against the shipped example applications."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from test_runtime import FIXTURE, HUG, api_request, server


def legacy(snapshot, *, assets=True):
    # These shapes match verified protocol 18/22 and 14 exports respectively.
    result = deepcopy(snapshot)
    for binding in result["bindings"]:
        del binding["actor"]
    if not assets:
        del result["assets"]
    return result


class LegacyReview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("issues/issues.py", "issues/tracker.py", "board/board.py"):
            shutil.copy(FIXTURE.parents[1] / name, self.root)
        self.issues = self.root / "issues.py"
        self.ada, self.lin = secrets.token_hex(32), secrets.token_hex(32)
        self.enterContext(
            patch.dict(os.environ, ISSUES_ADA_TOKEN=self.ada, ISSUES_LIN_TOKEN=self.lin)
        )

    def run_json(self, *args, expected, **env):
        result = subprocess.run(
            [HUG, *args, "--json"],
            cwd=self.root,
            check=False,
            env=dict(os.environ, **env),
            capture_output=True,
            text=True,
            timeout=15,
        )
        for private in (
            self.ada,
            self.lin,
            "_actor",
            "_current_user",
            "_staff_note",
            "test-value",
        ):
            self.assertNotIn(private, result.stdout + result.stderr)
        self.assertEqual(result.returncode, expected, result)
        return json.loads(result.stdout)

    def export(self, module="issues.py"):
        return self.run_json(
            "inspect", "--runtime", module, expected=0, HUG_PYTHON=sys.executable
        )

    def review(self, before, after):
        for name, data in (("before", before), ("after", after)):
            (self.root / name).write_text(json.dumps(data), encoding="utf-8")
        report = self.run_json(
            "diff",
            "--strict",
            "before",
            "after",
            expected=1,
            PATH="",
            HUG_PYTHON="absent",
        )
        self.assertTrue(report["review"])
        self.assertTrue(all(item["review"] for item in report["changes"]))
        return report["changes"]

    def test_page_output_and_asset_gaps_are_independent_of_access(self):
        for page, guarded in (("tracker.py", True), ("board.py", False)):
            current = self.export(page)
            self.assertIs(current["bindings"][0]["actor"], guarded)
            for assets in (True, False):
                previous = legacy(current, assets=assets)
                for old, new in (
                    (previous, current),
                    (current, previous),
                    (previous, previous),
                ):
                    with self.subTest(page=page, assets=assets):
                        changes = self.review(old, new)
                        self.assertEqual(len(changes), 1 + guarded + (not assets))
                        messages = [change["message"] for change in changes]
                        self.assertTrue(
                            any("public output fields unknown" in m for m in messages)
                        )
                        self.assertEqual(
                            any("actor binding unknown" in m for m in messages), guarded
                        )
                        self.assertEqual(
                            any("asset registrations unknown" in m for m in messages),
                            not assets,
                        )

    def test_nested_exposure_survives_missing_provider_and_asset_evidence(self):
        source = self.issues.read_text(encoding="utf-8").replace(
            "    revision: int = 1",
            '    revision: int = 1\n    _staff_note: str = "test-value"',
        )
        self.issues.write_text(source, encoding="utf-8")
        previous = legacy(self.export(), assets=False)
        self.issues.write_text(
            source.replace("_staff_note", "staff_note"), encoding="utf-8"
        )
        changes = self.review(previous, self.export())
        self.assertCountEqual(
            [item["kind"] for item in changes],
            ["unknown"] + ["providers_unknown"] * 4 + ["output_added"] * 3,
        )
        self.assertCountEqual(
            [
                (c["binding"]["kind"], c["binding"]["name"], c["field"])
                for c in changes
                if c["kind"] == "output_added"
            ],
            [
                ("get", "/issues", "staff_note"),
                ("post", "/issues", "staff_note"),
                ("post", "/issues/status", "issue.staff_note"),
            ],
        )
        with server(self.root, "issues.py", dev=True) as host:
            headers = {"Authorization": f"Bearer {self.ada}"}
            status, body = api_request(host, "/issues", '{"title":"Sample"}', **headers)
            self.assertEqual(status, 200)
            issue = json.loads(body)
            self.assertEqual(issue["staff_note"], "test-value")
            self.assertEqual(
                json.loads(api_request(host, "/issues", **headers)[1]), [issue]
            )
            update = {"issue_id": issue["issue_id"], "revision": 1, "status": "closed"}
            status, body = api_request(
                host, "/issues/status", json.dumps(update), **headers
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["issue"]["staff_note"], "test-value")

    def test_equal_actor_declarations_cannot_prove_account_isolation(self):
        source = self.issues.read_text(encoding="utf-8")
        baseline = self.export()
        for code, isolated in (
            (source, True),
            (source.replace("return owner", 'return "ada"'), False),
        ):
            self.issues.write_text(code, encoding="utf-8")
            current = self.export()
            self.assertEqual(current, baseline)
            for before, declaration in (
                (legacy(baseline), "unknown"),
                (baseline, "retained"),
            ):
                changes = self.review(before, current)
                self.assertEqual(len(changes), 4)
                for change in changes:
                    self.assertEqual(change["kind"], "providers_unknown")
                    self.assertIn(f"actor binding {declaration}", change["message"])
            with server(self.root, "issues.py", dev=True) as host:
                status, body = api_request(
                    host,
                    "/issues",
                    '{"title":"Ada only"}',
                    Authorization=f"Bearer {self.ada}",
                )
                self.assertEqual(status, 200)
                self.assertEqual(api_request(host, "/issues")[0], 403)
                status, rows = api_request(
                    host, "/issues", Authorization=f"Bearer {self.lin}"
                )
                self.assertEqual(status, 200)
                self.assertEqual(
                    json.loads(rows), [] if isolated else [json.loads(body)]
                )
