"""Run an edited, previously saved protected page without the designer."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_generated_actor import AUTH
from test_generated_repeated_tables import TASKS
from test_page_cases import link, section
from test_runtime import request, server

GENERATOR = os.environ.get("HUG_COPY_FIXTURE")
APP = """from pathlib import Path

import hug
from auth import identify
from tasks import recent, save

Path("imported").touch()


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(save, clear_on_success=["text"])
    return hug.row(
        hug.column(
            editor,
            hug.table(recent, columns=["text"], page_size=1, refresh_on=editor.success),
            key="desk",
        ),  # Existing desk 📦
    )
"""


@unittest.skipUnless(GENERATOR, "Set HUG_COPY_FIXTURE to copy_fixture")
class SavedCopy(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.files = {"auth.py": AUTH, "tasks.py": TASKS, "app.py": APP}

    def copy(self):
        result = subprocess.run(
            [Path(GENERATOR).resolve()],
            cwd=self.root,
            input=json.dumps(self.files),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(list(self.root.iterdir()), [])
        return result

    def test_provider_change_blocks_copy(self):
        self.files["auth.py"] = AUTH.replace("def identify(", "def another(")
        result = self.copy()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_guard_and_success_events_are_local_to_each_placement(self):
        result = self.copy()
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal), {"app.py"})
        self.assertEqual(proposal["app.py"].count("# Existing desk 📦"), 1)
        self.assertIn("refresh_on=editor_copy.success", proposal["app.py"])
        for name, text in (self.files | proposal).items():
            (self.root / name).write_text(text, encoding="utf-8")
        host = self.enterContext(server(self.root, "app.py", dev=True))
        log = self.root / "calls"
        self.assertTrue((self.root / "imported").exists())
        self.assertEqual(request(host)[0], 403)
        self.assertFalse(log.exists())
        status, cookie, page = request(host, Authorization="test a")
        self.assertEqual(status, 200)
        headers = {"Authorization": "test a", "Cookie": cookie.split(";")[0]}
        expected = ["Ada read 0 1", "Ada read 0 1"]
        self.assertEqual(log.read_text().splitlines(), expected)
        self.assertNotIn("private-marker", page)
        for group, other in (("desk", "desk_copy"), ("desk_copy", "desk")):
            form, table = f"{group}.save", f"{group}.recent"
            control = section(page, "form", form)
            fields = dict(
                re.findall(
                    r'<input type="hidden" name="([^"]+)" value="([^"]*)"', control
                )
            )
            self.assertEqual(fields["_hug_form"], form)
            self.assertIn(f'data-refresh-on="{form}"', section(page, "section", table))
            self.assertIn(f"cursor.{table}=", link(page, table, "older"))
            enhanced = headers | {"X-Hug-Form": form}
            fields["text"] = f"From {group}"
            self.assertEqual(request(host, fields, **enhanced)[0], 303)
            expected.append(f"Ada save From {group}")
            self.assertEqual(log.read_text().splitlines(), expected)
            status, _, feedback = request(host, **enhanced)
            self.assertEqual(status, 200)
            self.assertIn("Saved.", section(feedback, "form", form))
            self.assertIn(f"<td>From {group}</td>", section(feedback, "section", table))
            self.assertNotIn(f'data-hug-form="{other}.save"', feedback)
            self.assertNotIn(f'data-hug-table="{other}.recent"', feedback)
            expected.append("Ada read 0 1")
            self.assertEqual(log.read_text().splitlines(), expected)

        (self.root / "revoked-Ada").touch()
        self.assertEqual(request(host, fields, **enhanced)[0], 403)
        for key in ("desk.recent", "desk_copy.recent"):
            status, _, denied = request(host, **headers, **{"X-Hug-Table": key})
            self.assertEqual(status, 403)
            self.assertNotIn("From desk", denied)
        self.assertEqual(log.read_text().splitlines(), expected)
