"""Use the guarded web project's saved Python in Qt, then change the review address."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
)

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import native_blog as journal
from test_runtime import HUG, SUFFIX, api, environment, request, server

MARKER = b'\nPath(__file__).with_name("imported").touch()\n'
KEY = Qt.Key


class Guarded(unittest.TestCase):
    wait = journal.Journal.wait
    native = journal.Journal.native
    command = journal.Journal.command
    replay = journal.Journal.replay
    save = journal.Journal.save

    @classmethod
    def setUpClass(cls):
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Set QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Run in a fresh offscreen process.")
        cls.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.worker).with_name("hug" + SUFFIX)
        if not (
            cls.hug.read_bytes() == HUG.read_bytes() and cls.hug.parent != HUG.parent
        ):
            raise RuntimeError("Use the same Hug wheel in the separate runtime.")
        data = subprocess.check_output(
            [
                os.environ.get("HUG_STUDIO_BROWSER_PYTHON", sys.executable),
                "-IB",
                HERE / "native_issue_web.py",
            ],
            timeout=90,
        )
        files = json.loads(data)
        cls.actions = files["desk.py"].encode()
        cls.pages = files["app.py"].encode()
        cls.moved = cls.pages.replace(b'@hug.page("/",', b'@hug.page("/reports",')
        cls.queue = cls.pages.replace(b'@hug.page("/triage",', b'@hug.page("/review",')

    def credentials(self):
        return {
            "TRIAGE_TRIAL_" + user: secrets.token_hex(24)
            for user in ("LIN", "SAM", "ADA")
        }

    def desktop(self, pages, case, role, route=None):
        with tempfile.TemporaryDirectory(prefix="Desk runtime ") as folder:
            root = Path(folder)
            package = root / "reception"
            package.mkdir()
            (root / "desk.py").write_bytes(self.actions)
            (package / "app.py").write_bytes(pages)
            (package / "__init__.py").write_bytes(
                (HERE / "native_issue_window.py").read_bytes()
            )
            values = self.credentials()
            process = subprocess.run(
                [
                    self.hug,
                    "ui",
                    "--native",
                    *(["--page", route] if route else []),
                    "--sign-in",
                    "reception/app.py",
                ],
                check=False,
                cwd=root,
                env=dict(
                    environment(self.worker), **values, ISSUE_CASE=case, ISSUE_ROLE=role
                ),
                capture_output=True,
                text=True,
                timeout=15,
            )
            logs = process.stdout + process.stderr
            self.assertFalse(any(token in logs for token in values.values()))
            self.assertEqual(process.returncode, 2 if case == "deny" else 0, logs)
            self.assertTrue((root / "prompted").is_file(), logs)
            self.assertEqual(
                (root / "checked").exists(), case in ("report", "review"), logs
            )
            if case == "deny":
                self.assertIn("Access required.", process.stderr)
            self.assertEqual((root / "desk.py").read_bytes(), self.actions)
            self.assertEqual((package / "app.py").read_bytes(), pages)

    def test_web_saved_reporter(self):
        self.desktop(self.pages, "cancel", "LIN")
        self.desktop(self.pages, "deny", "ADA")
        self.desktop(self.pages, "report", "LIN")

    def test_web_saved_reviewer(self):
        self.desktop(self.pages, "deny", "LIN", "/triage")
        self.desktop(self.pages, "review", "ADA", "/triage")

    def route(self, provider, new_route, expected):
        doc = self.window.draft.opened
        self.assertEqual(doc["actor"]["name"], provider)
        self.assertEqual(doc["actor"]["path"], "desk.py")
        self.assertEqual([r["guarded"] for r in doc["site_routes"]], [True, True])
        writer, reader = doc["page"]["root"]["children"][-2:]
        self.assertNotIn("_actor", writer["fields"])
        self.assertEqual(reader["fields"], ["number", "title", "status", "revision"])
        self.assertEqual(
            reader["properties"]["refresh_on"]["value"], writer["binding"] + ".success"
        )
        self.assertEqual(
            set(reader.get("preview_filters", [{}])[0].get("choices", [])),
            {"open", "investigating", "resolved", "all"}
            if provider == "reviewer"
            else set(),
        )
        canvas = self.window.canvas
        self.assertFalse(canvas.findChild(QPushButton, "submit").isEnabled())
        self.assertEqual(canvas.findChild(QTableWidget).rowCount(), 0)
        before = self.source.read_bytes()
        form = self.command("route")
        form.route.setText(new_route)
        (button,) = [
            b for b in form.findChildren(QPushButton) if b.text() == "Review Python"
        ]
        QTest.keyClick(button, KEY.Key_Space)
        self.wait(lambda: not self.window.pending and self.app.activeModalWidget())
        dialog = self.app.activeModalWidget()
        self.assertIsNot(dialog, form, form.review_error.text())
        fields = {
            p.accessibleName(): p.toPlainText()
            for p in dialog.findChildren(QPlainTextEdit)
        }
        self.assertIn(
            f"Keep _actor bound to {provider} in desk.py", fields["Access and effects"]
        )
        self.assertEqual(self.replay(before, fields["Python changes"]), expected)
        self.assertEqual(self.source.read_bytes(), before)
        save = dialog.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Save
        )
        self.assertFalse(save.isEnabled())
        QTest.keyClick(dialog.findChild(QCheckBox), KEY.Key_Space)
        self.assertTrue(save.isEnabled())
        return form, save

    def check_project(self, pages, actions):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()},
            {"desk.py": actions, "app.py": pages},
        )

    def refused_launch(self, *args, expected):
        result = subprocess.run(
            [HUG, "ui", "--native", *args, "app.py"],
            env=environment(sys.executable),
            cwd=self.root,
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn(expected, result.stderr)

    def check_web(self, pages):
        with server(
            self.root,
            HUG,
            "design",
            "--web",
            "--no-open",
            "app.py",
            python=sys.executable,
        ) as editor:
            targets = api(editor, "project")["targets"]
            for provider, name, route in (
                ("reporter", "reports", "/"),
                ("reviewer", "triage", "/review"),
            ):
                index = next(i for i, t in enumerate(targets) if t["name"] == name)
                doc = api(editor, "open", target=index)
                self.assertEqual(doc["actor"]["name"], provider)
                self.assertEqual(doc["page"]["route"], route)
                self.assertNotIn("_actor", doc["html"])
        self.check_project(pages, self.actions)
        values = self.credentials()

        def headers(role):
            return {"Authorization": "Bearer " + values["TRIAGE_TRIAL_" + role]}

        with (
            patch.dict(os.environ, values),
            server(self.root, self.hug, "dev", "app.py", python=self.worker) as url,
        ):
            for path, allow, deny, heading in (
                ("/", "LIN", "ADA", "My reports"),
                ("/review", "ADA", "SAM", "Review queue"),
            ):
                request(url, path, status=403)
                request(url, path, headers=headers(deny), status=403)
                html, _ = request(url, path, headers=headers(allow))
                self.assertIn(heading, html)
                self.assertNotIn('name="_actor"', html)
            request(url, "/triage", headers=headers("ADA"), status=404)
        self.assertEqual(self.source.read_bytes(), pages)
        self.assertEqual(self.desk.read_bytes(), self.actions)

    def test_dependency_conflict_and_reviewed_address_change(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Desk editor "))
        ).resolve()
        self.source = self.root / "app.py"
        self.source.write_bytes(self.pages)
        self.desk = self.root / "desk.py"
        static = self.actions + MARKER
        self.desk.write_bytes(static)
        with self.native("reports") as w:
            form, save = self.route("reporter", "/reports", self.moved)
            revision = w.draft.opened["revision"]
            changed = static.replace(
                b"def reporter(request)", b"# external review\ndef reporter(request)"
            )
            self.desk.write_bytes(changed)
            self.save(save)
            self.check_project(self.pages, changed)
            self.assertTrue(form.isVisible())
            self.assertIn("changed", form.review_error.text())
            self.assertEqual(form.route.text(), "/reports")
            QTest.keyClick(form, KEY.Key_Escape)
            self.wait(lambda: w.draft.opened["revision"] != revision and not w.pending)
            self.check_project(self.pages, changed)
        with self.native("triage"):
            self.save(self.route("reviewer", "/review", self.queue)[1])
            self.check_project(self.queue, changed)

        # Remove test instrumentation and the simulated external comment. Run
        # only the known source and the exact, separately reviewed page bytes.
        self.desk.write_bytes(self.actions)
        reviewed = self.source.read_bytes()
        self.assertEqual(reviewed, self.queue)
        self.refused_launch(
            "--page", "/triage", "--sign-in", expected="fixed component page"
        )
        self.refused_launch("--page", "/review", expected="--sign-in")
        self.check_web(reviewed)
        self.desktop(reviewed, "deny", "SAM", "/review")
        self.desktop(reviewed, "review", "ADA", "/review")


if __name__ == "__main__":
    unittest.main()
