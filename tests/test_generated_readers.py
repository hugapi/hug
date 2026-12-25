"""Observe actual reader calls, including redirects and targeted table reads."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_generated_actor import AUTH
from test_page_cases import link
from test_runtime import request, server

GENERATOR = os.environ.get("HUG_READERS_FIXTURE")

TASKS = """from pathlib import Path

import hug

def record(event):
    with Path("calls").open("a") as log:
        print(event, file=log)

def save(text: str, *, _actor: str):
    if _actor != "Ada":
        raise PermissionError
    record("save")
    Path("latest").write_text(text)

def open_tasks():
    record("open")
    current = Path("latest")
    return [{"text": current.read_text() if current.exists() else "First task"}]

def recent_tasks(cursor: str | None = None, limit: int = 1):
    record(f"recent {cursor} {limit}")
    if cursor is None:
        return hug.Page([{"text": "Recent task"}], next_cursor="older")
    return hug.Page([{"text": "Earlier task"}])
"""

BOTH = ["open", "recent None 1"]


@unittest.skipUnless(
    GENERATOR, "Set HUG_READERS_FIXTURE to the readers_fixture executable"
)
class ReaderFixture(unittest.TestCase):
    tasks = TASKS

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        files = {"auth.py": AUTH, "tasks.py": self.tasks}
        result = subprocess.run(
            [Path(GENERATOR).resolve()],
            cwd=self.root,
            input=json.dumps(files),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal), {"app.py"})
        for name, source in (files | proposal).items():
            (self.root / name).write_text(source, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))


class GeneratedReadersTests(ReaderFixture):
    def calls(self):
        log = self.root / "calls"
        return log.read_text().splitlines() if log.exists() else []

    def load(self, authorization):
        status, cookie, page = request(self.host, Authorization=authorization)
        self.assertEqual(status, 200, page)
        self.assertIn("First task", page)
        self.assertIn("Recent task", page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertEqual(page.count(f'data-refresh-on="{fields["_hug_form"]}"'), 2)
        fields["text"] = "New task"
        headers = {"Authorization": authorization, "Cookie": cookie.split(";")[0]}
        return headers, fields, link(page, "recent_tasks", "older")

    def test_denial_precedes_reads_and_failed_write_never_refreshes(self):
        for headers in ({}, {"Authorization": "denied"}):
            for key in (None, "open_tasks", "recent_tasks"):
                target = {"X-Hug-Table": key} if key else {}
                self.assertEqual(request(self.host, **headers, **target)[0], 403)
        self.assertEqual(self.calls(), [])
        viewer, fields, _ = self.load("test b")
        self.assertEqual(self.calls(), BOTH)
        self.assertEqual(request(self.host, fields, **viewer)[0], 403)
        self.assertEqual(self.calls(), BOTH)

    def test_success_refreshes_both_then_each_read_rechecks_access(self):
        headers, fields, older = self.load("test a")
        form = headers | {"X-Hug-Form": fields["_hug_form"]}
        self.assertEqual(request(self.host, fields, **form)[0], 303)
        self.assertEqual(self.calls(), BOTH + ["save"])
        status, _, page = request(self.host, **form)
        self.assertEqual(status, 200)
        self.assertIn("New task", page)
        self.assertIn("Recent task", page)
        self.assertEqual(self.calls(), BOTH + ["save"] + BOTH)
        table = headers | {"X-Hug-Table": "recent_tasks"}
        status, _, page = request(self.host, path=older, **table)
        self.assertEqual(status, 200)
        self.assertIn("Earlier task", page)
        self.assertNotIn("New task", page)
        before = BOTH + ["save"] + BOTH + ["recent older 1"]
        self.assertEqual(self.calls(), before)

        (self.root / "revoked-Ada").touch()
        self.assertEqual(request(self.host, path=older, **table)[0], 403)
        for key in ("open_tasks", "recent_tasks"):
            self.assertEqual(
                request(self.host, **headers, **{"X-Hug-Table": key})[0], 403
            )
        self.assertEqual(self.calls(), before)

    def test_revocation_between_write_and_redirect_blocks_both_readers(self):
        headers, fields, _ = self.load("test a")
        self.assertEqual(request(self.host, fields, **headers)[0], 303)
        (self.root / "revoked-Ada").touch()
        for options in (headers, headers | {"X-Hug-Form": fields["_hug_form"]}):
            status, _, page = request(self.host, **options)
            self.assertEqual(status, 403)
            self.assertNotIn("New task", page)
        self.assertEqual(request(self.host, fields, **headers)[0], 403)
        self.assertEqual(self.calls(), BOTH + ["save"])


class GeneratedScopedReaders(ReaderFixture):
    tasks = (
        TASKS.replace("def open_tasks():", "def open_tasks(*, _actor: str):")
        .replace('"First task"', '_actor + " task"')
        .replace("limit: int = 1)", "limit: int = 1, *, _actor: str)")
        .replace('"Recent task"', '_actor + " recent"')
    )

    def test_generated_readers_rebind_identity_on_each_request(self):
        status, cookie, page = request(self.host, Authorization="test a")
        self.assertEqual(status, 200)
        self.assertIn("Ada task", page)
        self.assertIn("Ada recent", page)
        for key, label in [("recent_tasks", "recent"), ("open_tasks", "task")]:
            status, _, page = request(
                self.host,
                Authorization="test b",
                Cookie=cookie.split(";")[0],
                **{"X-Hug-Table": key},
            )
            self.assertEqual(status, 200)
            self.assertIn("Lin " + label, page)
            self.assertNotIn("Ada", page)
