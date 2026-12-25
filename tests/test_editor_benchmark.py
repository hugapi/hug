"""Fail the editor measurement on incorrect or stale responses."""

import io
import json
import os
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "editor.py"
DRIVER = runpy.run_path(str(SCRIPT))


class EditorBenchmark(unittest.TestCase):
    def test_rename_preserves_old_reset_until_repaired(self):
        fixture = DRIVER["fixture"]
        stale, site, declaration = fixture(2, "text_1", "message_1", "stale")
        lines = stale.decode().splitlines()
        self.assertIn("message_1: str", lines[declaration["line"]])
        call = lines[site["line"]]
        utf16 = call.encode("utf-16-le")
        tail = utf16[2 * site["character"] :].decode("utf-16-le")
        self.assertTrue(tail.startswith('text_1"'))
        fixed = fixture(2, "text_1", "message_1", "ready")[0]
        self.assertEqual(fixed, stale.replace(b'"text_1"', b'"message_1"'))
        self.assertIn(b'Path("executed").touch()', fixed)

    def test_rejects_wrong_version_and_private_data(self):
        for version, payload in [(1, ""), (2, DRIVER["CANARY"])]:
            response = {
                "method": "textDocument/publishDiagnostics",
                "params": {
                    "uri": "scratch",
                    "version": version,
                    "diagnostics": [],
                    "extra": payload,
                },
            }
            body = json.dumps(response).encode()
            header = f"Content-Length: {len(body)}\r\n\r\n".encode()
            client = DRIVER["Client"](
                SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(header + body))
            )
            with self.assertRaises(RuntimeError):
                client.update("didChange", "scratch", 2, b"def f(): pass")

    def test_missing_findings_or_stale_navigation_cannot_count_as_success(self):
        with self.assertRaises(RuntimeError):
            DRIVER["check_codes"]("stale", [{"code": "HUG-FORM-001"}])
        client = Mock()
        client.ask.return_value = {"uri": "scratch"}
        with self.assertRaisesRegex(RuntimeError, "Stale definition"):
            DRIVER["check_links"](client, "scratch", "broken", {}, {}, "new")

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1" and os.environ.get("HUG_BIN"),
        "requires HUG_TEST_LSP=1 and HUG_BIN with experimental-lsp",
    )
    def test_real_cli_and_server_cross_document_round_trip(self):
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                SCRIPT,
                "--hug",
                os.environ["HUG_BIN"],
                "--documents",
                "2",
                "--helpers",
                "5",
                "--warmup",
                "1",
                "--rounds",
                "3",
            ],
            check=True,
            timeout=25,
            capture_output=True,
            text=True,
        )
        self.assertNotIn(DRIVER["CANARY"], run.stdout + run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(len(report["samples"]), 9)
        self.assertEqual([s["version"] for s in report["samples"]], list(range(5, 14)))
        self.assertEqual(set(report["summary_ns"]), {"broken", "ready", "stale"})
        self.assertIn("closed", report["worker_kib"])
