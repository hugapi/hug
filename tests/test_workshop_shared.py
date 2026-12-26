"""Verify the private, disposable two-client exercise using the installed wheel."""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import request, server

SHARED = Path(__file__).resolve().parents[1] / "examples/workshop/shared"


class SharedWorkshop(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(SHARED / "file.py", self.root)

    def test_two_local_clients_restart_and_expiry(self):
        shutil.copy(SHARED / "trial.py", self.root)
        run = subprocess.run(
            [sys.executable, "-IB", "trial.py"],
            cwd=self.root,
            env=dict(
                os.environ,
                TMPDIR=str(self.root),
                TEMP=str(self.root),
                TMP=str(self.root),
            ),
            check=True,
            text=True,
            capture_output=True,
            timeout=45,
        )
        for result in (
            "outsider was denied",
            "stale edit was refused",
            "Revoked access",
            "exactly three rows",
            "expired session was denied",
        ):
            self.assertIn(result, run.stdout)
        self.assertIsNone(re.search(r"[0-9a-f]{64}", run.stdout + run.stderr))
        self.assertEqual(
            sorted(p.name for p in self.root.iterdir()), ["file.py", "trial.py"]
        )

    def test_malformed_ambiguous_and_expired_membership_cannot_grant_access(self):
        token = secrets.token_hex(32)
        valid = {"token": token, "expires": time.time() + 60}
        sessions = self.root / "sessions.json"
        with server(self.root, "file.py", dev=True) as host:

            def visit(expected):
                status, _, body = request(host, Authorization="Bearer " + token)
                self.assertEqual(status, expected)
                self.assertFalse(token in body)

            visit(403)
            for data in (
                [],
                {"Ada": {}},
                {"Ada": valid, "Lin": valid},
                {"Ada": valid | {"expires": "never"}},
                {"Ada": valid | {"expires": float("nan")}},
                {"Ada": valid | {"expires": float("inf")}},
                {"Ada": valid | {"expires": 0}},
                {token: valid},
            ):
                sessions.write_text(json.dumps(data), encoding="utf-8")
                visit(403)
            sessions.write_text(json.dumps({"Ada": valid}), encoding="utf-8")
            visit(200)
        self.assertFalse((self.root / "shared.sqlite3").exists())
