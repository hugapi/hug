"""Apply a complete public repair and exercise adjacent guarded forms unchanged."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_generated_actor import AUTH
from test_runtime import request, server

GENERATOR = os.environ.get("HUG_REPAIR_BATCH_FIXTURE")

APP = """import hug
from auth import identify
from actions import send, review

@hug.page("/")
def home():
    message = hug.form(send, clear_on_success=["title", "text"], focus_on_success="text")
    return message

@hug.page("/again")
def again():
    message = hug.form(send, clear_on_success=["text"], focus_on_success="title")
    return message

@hug.page("/staff", provide={"_actor": identify})
def staff(*, _actor):
    message = hug.form(review, clear_on_success=["text"], focus_on_success="title")
    return message
"""

SEND = """from pathlib import Path

def send(email: str, title: str, text: str):
    with Path("saved").open("a") as log:
        print(email, title, text, file=log)
"""

REVIEW = """
def review(title: str, text: str, *, _actor: str):
    with Path("saved").open("a") as log:
        print(_actor, title, text, file=log)
"""

BEFORE = {"app.py": APP, "auth.py": AUTH, "actions.py": SEND + REVIEW}
RENAMED = SEND.replace("title", "subject").replace("text", "body")
AFTER = BEFORE | {"actions.py": RENAMED + REVIEW}
CHOICES = [
    {"path": "app.py", "page": page, "form": "message", "old": old, "new": new}
    for page in ("home", "again")
    for old, new in (("title", "subject"), ("text", "body"))
]


@unittest.skipUnless(
    GENERATOR, "Set HUG_REPAIR_BATCH_FIXTURE to the repair_batch executable"
)
class RepairBatchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def propose(self, after, choices):
        proc = subprocess.run(
            [Path(GENERATOR).resolve()],
            cwd=self.root,
            input=json.dumps([BEFORE, after, choices]),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(list(self.root.iterdir()), [])
        return proc

    def test_no_partial_result_for_missing_or_guarded_selections(self):
        partial = self.propose(AFTER, CHOICES[:-1])
        self.assertNotEqual(partial.returncode, 0)
        self.assertIn("again.message", partial.stderr)
        self.assertEqual(partial.stdout, "")

        both = AFTER | {"actions.py": RENAMED + REVIEW.replace("text", "body")}
        guarded = self.propose(both, CHOICES + [CHOICES[-1] | {"page": "staff"}])
        self.assertNotEqual(guarded.returncode, 0)
        self.assertEqual(guarded.stdout, "")
        public = self.propose(both, CHOICES)
        self.assertEqual(public.returncode, 0, public.stderr)
        proposal = json.loads(public.stdout)
        self.assertIn("staff", "\n".join(proposal["review"]))
        self.assertIn(
            APP[APP.index('@hug.page("/staff"') :], proposal["files"]["app.py"]
        )

    def submit(self, host, path, values, **headers):
        status, cookie, page = request(host, path=path, **headers)
        self.assertEqual(status, 200, page)
        hidden = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        headers["Cookie"] = cookie.split(";")[0]
        status, _, result = request(host, hidden | values, path=path, **headers)
        self.assertEqual(status, 303, result)
        status, _, page = request(host, path=path, **headers)
        self.assertEqual(status, 200, page)
        self.assertNotIn('aria-invalid="true"', page)
        return page

    def test_two_pages_keep_different_success_rules_and_staff_access(self):
        proc = self.propose(AFTER, CHOICES)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        files = json.loads(proc.stdout)["files"]
        public, staff = APP.split('@hug.page("/staff"')
        expected = public.replace('"text"', '"body"').replace('"title"', '"subject"')
        self.assertEqual(files, {"app.py": expected + '@hug.page("/staff"' + staff})
        for name, source in (AFTER | files).items():
            (self.root / name).write_text(source, encoding="utf-8")

        with server(self.root, "app.py", dev=True) as host:
            values = {"email": "ada@example.org", "subject": "News", "body": "Update"}
            home = self.submit(host, "/", values)
            self.assertIn('value="ada@example.org"', home)
            self.assertNotIn('value="News"', home)
            self.assertNotIn('value="Update"', home)
            self.assertIn('name="body" autofocus', home)

            again = self.submit(host, "/again", values | {"body": "Followup"})
            self.assertIn('value="News"', again)
            self.assertNotIn('value="Followup"', again)
            self.assertIn('name="subject" autofocus', again)

            self.assertEqual(request(host, path="/staff")[0], 403)
            staff = self.submit(
                host,
                "/staff",
                {"title": "Draft", "text": "Note"},
                Authorization="test b",
            )
            self.assertIn('name="title" autofocus', staff)
            self.assertIn('value="Draft"', staff)
            self.assertNotIn('value="Note"', staff)
        self.assertEqual(
            (self.root / "saved").read_text().splitlines(),
            [
                "ada@example.org News Update",
                "ada@example.org News Followup",
                "Lin Draft Note",
            ],
        )
