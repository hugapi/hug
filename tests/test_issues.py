"""Exercise the example's public routes through the installed worker."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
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
            self.assertEqual(set(first), {"title", "issue_id", "status", "revision"})
            self.assertEqual(first["status"], "open")
            self.assertEqual(self.call(host, self.ada), [first])
            self.assertEqual(self.call(host, self.lin), [second])

            path = "/issues/status"
            update = {"issue_id": first["issue_id"], "status": "closed", "revision": 1}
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

            self.call(
                host,
                self.ada,
                path,
                {"issue_id": first["issue_id"], "status": "closed"},
                expected=400,
            )
            closed = dict(first, status="closed", revision=2)
            self.assertEqual(
                self.call(host, self.ada, path, update),
                {"applied": True, "issue": closed},
            )
            # A late write based on revision 1 cannot undo this change.
            reopen = dict(update, status="open")
            self.assertEqual(
                self.call(host, self.ada, path, reopen),
                {"applied": False, "issue": closed},
            )
            self.assertEqual(self.call(host, self.ada), [closed])
            self.assertEqual(self.call(host, self.lin), [second])
            self.assertEqual(
                self.call(host, self.lin, path, reopen, expected=403), missing
            )
            self.assertEqual(
                self.call(host, self.ada, path, dict(reopen, revision=2)),
                {"applied": True, "issue": dict(first, revision=3)},
            )

    def test_concurrent_status_requests_consume_a_revision_once(self):
        with server(self.root, "issues.py", dev=True) as host:
            first = self.call(host, self.ada, payload={"title": "Concurrent review"})
            gate = Barrier(2)

            def send(status):
                gate.wait(timeout=5)
                return self.call(
                    host,
                    self.ada,
                    "/issues/status",
                    {
                        "issue_id": first["issue_id"],
                        "status": status,
                        "revision": first["revision"],
                    },
                )

            with ThreadPoolExecutor(max_workers=2) as clients:
                closed, opened = clients.map(send, ["closed", "open"])
            self.assertCountEqual([closed["applied"], opened["applied"]], [True, False])
            current = dict(
                first, status="closed" if closed["applied"] else "open", revision=2
            )
            self.assertEqual(closed["issue"], current)
            self.assertEqual(opened["issue"], current)
            self.assertEqual(self.call(host, self.ada), [current])

    def test_revoke_while_identified_writer_waits_for_account_access(self):
        # Instrument only the disposable copy. Pause one request after the
        # token matched, then inspect the revision before worker termination.
        app = self.root / "issues.py"
        with app.open("a") as fixture:
            fixture.write("""
from pathlib import Path
from time import sleep

original = _account

@contextmanager
def gated(actor):
    if Path("hold").exists():
        Path("hold").rename("waiting")
        for _ in range(500):
            if Path("release").exists():
                break
            sleep(.02)
        else:
            raise TimeoutError
    try:
        with original(actor) as mine:
            yield mine
    finally:
        if actor == "ada" and Path("release").exists():
            with _lock:
                Path("revision").write_text(",".join(str(i.revision) for i in _issues[actor].values()))

_account = gated
""")
        with server(self.root, "issues.py", dev=True) as host:
            first = self.call(host, self.ada, payload={"title": "Add units"})
            change = {"issue_id": first["issue_id"], "status": "closed", "revision": 1}
            path = "/issues/revoke"
            self.call(host, None, path, {}, expected=403)
            self.call(host, self.lin, path, {"_actor": "ada"}, expected=400)
            with ThreadPoolExecutor(max_workers=1) as client:
                (self.root / "hold").touch()
                pending = client.submit(
                    self.call, host, self.ada, "/issues/status", change, expected=403
                )
                try:
                    deadline = time.monotonic() + 3
                    while not (self.root / "waiting").exists():
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.01)
                    self.assertIs(self.call(host, self.ada, path, {}), True)
                finally:
                    (self.root / "release").touch()
                self.assertEqual(pending.result(timeout=5), b"")
            self.call(host, self.ada, expected=403)
            self.call(host, self.ada, payload={"title": "Denied"}, expected=403)
            self.call(host, self.ada, "/issues/status", change, expected=403)
            self.call(host, self.ada, path, {}, expected=403)
            self.assertEqual(self.call(host, self.lin), [])
            self.call(host, self.lin, "/issues/status", change, expected=403)
            lin = self.call(host, self.lin, payload={"title": "Still allowed"})
            self.assertEqual(self.call(host, self.lin), [lin])
            self.assertEqual((self.root / "revision").read_text(), "1")

    def test_registered_contract_keeps_actor_and_tokens_private(self):
        def inspect(flag):
            p = subprocess.run(
                [HUG, "inspect", "--runtime", "issues.py", flag],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                check=False,
                timeout=8,
            )
            self.assertEqual(p.returncode, 0)
            self.assertFalse(
                any(
                    value.encode() in p.stdout + p.stderr
                    for value in (self.ada, self.lin, "_actor")
                )
            )
            return json.loads(p.stdout)

        bindings = inspect("--json")["bindings"]
        self.assertEqual(len(bindings), 4)
        self.assertTrue(all(b["providers"] == 1 for b in bindings))
        paths = inspect("--openapi")["paths"]
        self.assertEqual(set(paths), {"/issues", "/issues/status", "/issues/revoke"})
        update = paths["/issues/status"]["post"]
        inputs = update["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(set(inputs["required"]), {"issue_id", "status", "revision"})
        response = update["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(set(response["properties"]), {"applied", "issue"})
        self.assertEqual(
            set(response["properties"]["issue"]["properties"]),
            {"issue_id", "title", "status", "revision"},
        )

    def test_no_automatic_tools_expose_the_handlers(self):
        for command in (
            ("serve", "issues.py:list_issues"),
            ("ui", "--no-open", "issues.py:create_issue"),
            ("run", "issues.py:list_issues"),
            ("run", "issues.py", "revoke"),
            ("ui", "--no-open", "issues.py:update_issue"),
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
