"""Run the documented edits on an installed copy with a disposable database."""

import importlib.util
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
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

from test_runtime import HUG, server_process

ROOT = Path(__file__).resolve().parents[1]
SOLO = ROOT / "examples/workshop_records/file.py"
TEAM = ROOT / "examples/workshop_team/app.py"
GUIDE = (ROOT / "docs/workshop-progression.md").read_text()


class Progression(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "file.py"
        shutil.copyfile(SOLO, self.source)
        self.env = dict(os.environ, HUG_PYTHON=sys.executable)

    def command(self, *args, code=0, cwd=None):
        result = subprocess.run(
            args,
            cwd=cwd or self.root,
            check=False,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr if code else result.stdout.strip()

    def python(self, expression, code=0):
        return self.command(
            sys.executable,
            "-IB",
            "-c",
            'import sys; sys.path.insert(0, "."); import file; ' + expression,
            code=code,
        )

    def share(self):
        task, page, members = re.findall(r"```python\n(.*?)```", GUIDE, re.DOTALL)
        self.assertIn(members[members.index("def identify") :], TEAM.read_text())
        original = self.source.read_text()
        shared = (
            '"""Both members may see every task."""'
            + original[
                original.index("\n") : original.index("@hug.requires_positive")
            ].replace("import hug", "import hug\nfrom members import identify")
            + task
            + "\n\n"
            + original[original.index("_tasks =") : original.index("def record")]
            + page
        )
        self.source.write_text(shared)
        (self.root / "members.py").write_text(members)
        self.command(HUG, "check", "--strict", "file.py")
        return shared, members

    def start(self):
        result = self.command(
            HUG, "run", "record", "--task.title", "Hinge", "--task.station", "Bench"
        )
        self.assertIn("Saved task 1.", result)
        return json.loads(self.command(HUG, "run", "recent"))

    def migrate(self):
        self.python('file._tasks.migrate(backup="before.db", check_requirements=True)')

    def test_progressive_edit_backup_and_restore(self):
        self.command(HUG, "check", "--strict", "file.py")
        self.command(HUG, "inspect", "file.py", "--data")
        db = self.root / "workshop.sqlite3"
        self.assertFalse(db.exists())
        refusal = self.command(
            HUG,
            "run",
            "record",
            "--task.title",
            "Probe",
            "--task.station",
            "Lathe",
            "--task.remind",
            code=2,
        )
        self.assertIn("task.remind (input_error): Choose a duration first.", refusal)
        original = self.start()
        (row,) = original
        self.assertEqual(row["title"], "Hinge")
        identity = "item, = file._tasks.snapshots().items; print(item.id, item.revision, item.record.created.isoformat())"
        initial = self.python(identity)
        self.assertIn(row["created"], initial)
        saved = db.read_bytes()
        shared, members = self.share()
        self.assertEqual(
            [
                sum(bool(line.strip()) for line in source.splitlines())
                for source in (SOLO.read_text(), shared, members)
            ],
            [23, 40, 6],
        )
        for args in (("file.py",), ("--runtime", "file.py", "record")):
            report = self.command(HUG, "inspect", *args, "--data")
            self.assertIn(
                'required when task.station equals "Saw"',
                report.replace("Required", "required"),
            )
            self.assertNotIn("task.author", report)
        self.assertIn("plan_migration()", self.python(identity, code=1))
        self.assertEqual(
            self.python("print(file._tasks.plan_migration())"),
            "Migration(fields=('station', 'author'), records=1)",
        )
        denied = self.python('file._tasks.migrate(backup="before.db")', code=1)
        self.assertIn("check_requirements=True", denied)
        self.assertEqual(saved, db.read_bytes())
        self.migrate()
        self.assertEqual(initial, self.python(identity))
        restore = self.root / "restore"
        restore.mkdir()
        shutil.copyfile(SOLO, restore / "file.py")
        shutil.copyfile(self.root / "before.db", restore / db.name)
        self.assertEqual(
            json.loads(self.command(HUG, "run", "recent", cwd=restore)), original
        )

    @contextmanager
    def app(self):
        output = self.root / "out"
        errors = self.root / "err"
        with server_process(
            [HUG, "web", "--no-open", "--sign-in", "file.py"],
            cwd=self.root,
            output=output,
            errors=errors,
            env=self.env,
        ) as child:
            deadline = time.monotonic() + 12
            while child.poll() is None and time.monotonic() < deadline:
                match = re.search(
                    r"http://127\.0\.0\.1:\d+/#\w{64}", output.read_text()
                )
                if match:
                    break
                time.sleep(0.02)
            else:
                self.fail(errors.read_text())
            url = urlsplit(match[0])

            def send(action, **kwargs):
                conn = HTTPConnection(url.netloc, timeout=5)
                try:
                    conn.request(
                        "POST",
                        "/session",
                        json.dumps(dict(action=action, **kwargs)),
                        {
                            "Origin": "http://" + url.netloc,
                            "Content-Type": "application/json",
                            "X-Hug-Session": url.fragment,
                        },
                    )
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    return json.loads(response.read())
                finally:
                    conn.close()

            yield send

    @unittest.skipUnless(
        sys.platform == "linux" and importlib.util.find_spec("hug_flutter"),
        "requires installed Flutter renderer",
    )
    def test_installed_two_members_after_restart(self):
        self.start()
        self.share()
        self.migrate()
        self.env.update(
            WORKSHOP_KIM=secrets.token_hex(32), WORKSHOP_JO=secrets.token_hex(32)
        )

        def read(access, show="Everyone"):
            return send("read", access=access, id="recent", filters={"show": show})

        with self.app() as send:
            self.assertTrue(send("sign_in", authorization="invalid")["denied"])
            jo = send("sign_in", authorization=self.env["WORKSHOP_JO"])["access"]
            kim = send("sign_in", authorization=self.env["WORKSHOP_KIM"])["access"]
            self.assertEqual(read(jo)["rows"][0][-1], "Earlier")
            self.assertEqual(read(jo, "Mine")["rows"], [])
            values = {"task.title": "Panel", "task.station": "Saw", "task.notes": ""}
            error = send("submit", access=jo, id="record", values=values)
            self.assertEqual(error["errors"]["task.notes"], "Name the cut.")
            values["task.notes"] = "Rip face"
            forged = send(
                "submit", access=jo, id="record", values=values | {"task.author": "Kim"}
            )
            self.assertNotIn("result", forged)
            self.assertEqual(read(jo, "Mine")["rows"], [])
            self.assertIn(
                "result", send("submit", access=jo, id="record", values=values)
            )
            self.assertEqual(read(kim, "Mine")["rows"], [])
            self.assertEqual([r[-1] for r in read(kim)["rows"]], ["Jo", "Earlier"])
        with self.app() as send:
            self.assertTrue(read(jo)["denied"])
            jo = send("sign_in", authorization=self.env["WORKSHOP_JO"])["access"]
            self.assertEqual([r[0] for r in read(jo)["rows"]], ["Panel", "Hinge"])
            self.assertEqual([r[0] for r in read(jo, "Mine")["rows"]], ["Panel"])
            (self.root / "Jo.revoked").touch()
            self.assertTrue(read(jo)["denied"])
