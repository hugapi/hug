"""Reject invalid measurements rather than timing stale cross-buffer results."""

import io
import json
import os
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from test_lsp import frame

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "editor_siblings.py"
DRIVER = runpy.run_path(str(SCRIPT))


def notice(uri, version, codes=()):
    return frame(
        {
            "method": "textDocument/publishDiagnostics",
            "params": {
                "uri": uri,
                "version": version,
                "diagnostics": [{"code": code} for code in codes],
            },
        }
    )


class EditorSiblings(unittest.TestCase):
    def test_every_dependent_needs_its_own_current_version_and_both_findings(self):
        check = DRIVER["check_dependents"]
        boards = {"a": 3, "b": 7}
        check(io.BytesIO(notice("b", 7) + notice("a", 3)), boards, "ready")
        for wrong in [
            b"",
            notice("a", 3),
            notice("b", 3),
            notice("c", 7),
            notice("b", 7, ["HUG-FORM-001"]),
        ]:
            with self.subTest(wrong=wrong), self.assertRaises(RuntimeError):
                check(io.BytesIO(notice("a", 3) + wrong), boards, "ready")
        for phase in ("stale", "broken", "closed"):
            with self.subTest(phase=phase), self.assertRaises(RuntimeError):
                check(io.BytesIO(notice("a", 3)), {"a": 3}, phase)

    def test_refuse_stale_or_misdirected_definition(self):
        client = Mock()
        client.ask.return_value = {
            "uri": "board",
            "range": {"start": DRIVER["DECLARATION"]},
        }
        for phase in ("stale", "broken", "ready", "closed"):
            with self.subTest(phase=phase), self.assertRaises(RuntimeError):
                DRIVER["check_links"](client, ["board"], "actions", phase)

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1" and os.environ.get("HUG_BIN"),
        "requires HUG_TEST_LSP=1 and HUG_BIN with experimental-lsp",
    )
    def test_smoke_all_workspace_sizes_and_exclude_warmup(self):
        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                SCRIPT,
                "--hug",
                os.environ["HUG_BIN"],
                "--rounds",
                "2",
                "--warmup",
                "1",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        self.assertNotIn(DRIVER["CANARY"], result.stdout + result.stderr)
        runs = json.loads(result.stdout)["runs"]
        self.assertEqual([run["forms"] for run in runs], [1, 8, 32])
        for run in runs:
            self.assertEqual(
                [row["version"] for row in run["samples"]], list(range(5, 11))
            )
            self.assertEqual(set(run["summary_ns"]), {"stale", "broken", "ready"})
            self.assertIn("closed", run["worker_kib"])
