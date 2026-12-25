"""Exercise the example's public routes through the installed worker."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import FIXTURE, HUG, api_request, server


class IssueTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="hug issues ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        shutil.copy(FIXTURE.parents[1] / "issues/issues.py", self.root)
        self.ada = secrets.token_hex(32)
        self.lin = secrets.token_hex(32)
        self.enterContext(
            patch.dict(os.environ, ISSUES_ADA_TOKEN=self.ada, ISSUES_LIN_TOKEN=self.lin)
        )

    def call(self, host, token, path="/issues", payload=None, *, expected=200):
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        body = None if payload is None else json.dumps(payload)
        status, raw = api_request(host, path, body, **headers)
        self.assertFalse(any(token.encode() in raw for token in (self.ada, self.lin)))
        self.assertEqual(status, expected)
        return json.loads(raw) if status == 200 else raw

    def test_authentication_and_private_input_denials_do_not_write(self):
        with server(self.root, "issues.py", dev=True) as host:
            for token in (None, "", secrets.token_hex(32)):
                self.call(host, token, expected=403)
                self.call(host, token, payload={"title": "Denied"}, expected=403)
            self.assertEqual(
                api_request(host, "/issues", Authorization=f"Basic {self.ada}")[0], 403
            )
            self.call(host, self.lin, "/issues?_actor=ada", expected=400)
            self.call(
                host,
                self.lin,
                payload={"title": "Denied", "_actor": "ada"},
                expected=400,
            )
            self.call(host, self.lin, payload={"title": "   "}, expected=400)
            self.assertEqual(self.call(host, self.ada), [])
            self.assertEqual(self.call(host, self.lin), [])

    def test_owner_only_lists_and_updates(self):
        with server(self.root, "issues.py", dev=True) as host:
            first = self.call(host, self.ada, payload={"title": "Add a unit label"})
            second = self.call(host, self.lin, payload={"title": "Test keyboard focus"})
            self.assertEqual(set(first), {"title", "issue_id", "status"})
            self.assertEqual(first["status"], "open")
            self.assertEqual(self.call(host, self.ada), [first])
            self.assertEqual(self.call(host, self.lin), [second])

            path = "/issues/status"
            update = {"issue_id": first["issue_id"], "status": "closed"}
            self.call(host, None, path, update, expected=403)
            denied = self.call(host, self.lin, path, update, expected=403)
            missing = self.call(
                host, self.lin, path, dict(update, issue_id="missing"), expected=403
            )
            self.assertEqual(denied, missing)
            self.assertNotIn(first["title"].encode(), denied)
            self.call(host, self.lin, path, dict(update, _actor="ada"), expected=400)
            self.call(
                host, self.ada, path, dict(update, status="invalid"), expected=400
            )
            self.assertEqual(self.call(host, self.ada), [first])

            closed = self.call(host, self.ada, path, update)
            self.assertEqual(closed, dict(first, status="closed"))
            self.assertEqual(self.call(host, self.ada), [closed])
            self.assertEqual(self.call(host, self.lin), [second])
            self.assertEqual(
                self.call(host, self.ada, path, dict(update, status="open")), first
            )

    def test_no_automatic_tools_expose_the_handlers(self):
        for command in (
            ("serve", "issues.py:list_issues"),
            ("ui", "--no-open", "issues.py:create_issue"),
            ("run", "issues.py:list_issues"),
        ):
            result = subprocess.run(
                [HUG, *command],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                check=False,
                timeout=8,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertFalse(
                any(token.encode() in result.stderr for token in (self.ada, self.lin))
            )

    def test_credentials_must_be_configured_and_distinct(self):
        for token in ("", "short", self.ada):
            result = subprocess.run(
                [sys.executable, "-IB", "issues.py"],
                cwd=self.root,
                env=dict(os.environ, ISSUES_LIN_TOKEN=token),
                capture_output=True,
                check=False,
                timeout=8,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"RuntimeError", result.stderr)
            self.assertFalse(self.ada.encode() in result.stderr)
