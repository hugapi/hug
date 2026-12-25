"""Exercise a Rust-generated page with fictional accounts in the installed worker."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

GENERATOR = os.environ.get("HUG_ACTOR_FIXTURE")

AUTH = """from pathlib import Path

def identify(request) -> str:
    accounts = {"test a": "Ada", "test b": "Lin"}
    account = accounts.get(request.authorization)
    if not account or Path("revoked-" + account).exists():
        raise PermissionError
    return account
"""

TASKS = """from pathlib import Path

def save(text: str, *, _actor: str) -> str:
    if text == "publish" and _actor != "Ada":
        raise PermissionError
    with Path("saved").open("a") as log:
        print(_actor, text, file=log)
    return f"Saved by {_actor}"
"""

PUBLIC = """import hug

@hug.page("/about")
def about():
    return hug.heading("About this demo")
"""


@unittest.skipUnless(GENERATOR, "Set HUG_ACTOR_FIXTURE to the actor_fixture executable")
class GeneratedActorTests(unittest.TestCase):
    def launch(self, mode):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.saved = root / "saved"
        files = {"auth.py": AUTH, "tasks.py": TASKS}
        if mode == "attach":
            files["app.py"] = PUBLIC
        result = subprocess.run(
            [Path(GENERATOR).resolve(), mode],
            cwd=root,
            input=json.dumps(files),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(root.iterdir()), [])
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal), {"app.py"})
        for name, source in (files | proposal).items():
            (root / name).write_text(source, encoding="utf-8")
        self.host = self.enterContext(server(root, "app.py", dev=True))
        self.assertEqual(request(self.host)[0], 403)
        self.assertEqual(request(self.host, Authorization="unknown")[0], 403)
        return root

    def form(self, authorization):
        status, cookie, page = request(self.host, Authorization=authorization)
        self.assertEqual(status, 200, page)
        self.assertIn("Save task", page)
        self.assertIn('name="text"', page)
        self.assertNotIn('name="_actor"', page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertIn("_hug_form", fields)
        self.assertIn("_hug_csrf", fields)
        return {"Cookie": cookie.split(";")[0], "Authorization": authorization}, fields

    def test_new_page_checks_identity_and_action_permission_on_every_submit(self):
        root = self.launch("new")
        ada, first = self.form("test a")
        lin, second = self.form("test b")
        publish = second | {"text": "publish"}
        self.assertEqual(request(self.host, publish, **lin)[0], 403)
        self.assertEqual(request(self.host, publish | {"_actor": "Ada"}, **lin)[0], 400)
        self.assertEqual(request(self.host, publish, Cookie=lin["Cookie"])[0], 403)
        self.assertFalse(self.saved.exists())

        self.assertEqual(request(self.host, first | {"text": "publish"}, **ada)[0], 303)
        self.assertEqual(request(self.host, second | {"text": "edit"}, **lin)[0], 303)
        for headers, expected, other in ((ada, "Ada", "Lin"), (lin, "Lin", "Ada")):
            status, _, page = request(self.host, **headers)
            self.assertEqual(status, 200)
            self.assertIn(f"Saved by {expected}", page)
            self.assertNotIn(f"Saved by {other}", page)

        (root / "revoked-Ada").touch()
        self.assertEqual(request(self.host, **ada)[0], 403)
        self.assertEqual(request(self.host, first | {"text": "retry"}, **ada)[0], 403)
        self.assertEqual(request(self.host, **lin)[0], 200)
        self.assertEqual(
            self.saved.read_text().splitlines(), ["Ada publish", "Lin edit"]
        )

    def test_attached_page_rejects_identity_switch_and_drops_previous_notices(self):
        self.launch("attach")
        status, _, public = request(self.host, path="/about")
        self.assertEqual(status, 200)
        self.assertIn("About this demo", public)
        ada, fields = self.form("test a")
        lin = ada | {"Authorization": "test b"}
        data = fields | {"text": "first draft"}
        self.assertEqual(request(self.host, data, **lin)[0], 409)
        self.assertFalse(self.saved.exists())
        self.assertEqual(request(self.host, data, **ada)[0], 303)
        status, _, page = request(self.host, **lin)
        self.assertEqual(status, 200)
        self.assertNotIn("first draft", page)
        self.assertNotIn("Saved by Ada", page)
        self.assertNotIn(fields["_hug_csrf"], page)
        self.assertEqual(request(self.host, data, **ada)[0], 403)
        self.assertEqual(self.saved.read_text().splitlines(), ["Ada first draft"])
