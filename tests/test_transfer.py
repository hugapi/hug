"""Rehearse the observer's examples. These checks cannot measure understanding."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from test_runtime import HUG, request, server

KIT = Path(__file__).resolve().parents[1] / "research/usability"
TRANSFER = KIT / "transfer"


class Transfer(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project = self.root / "project"
        self.project.mkdir()
        self.script = self.project / "garden.py"

    def cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, "run", "seed_trays", *args],
            check=False,
            cwd=self.project,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_starter_and_both_changes_still_work_without_hug(self):
        for source in ("garden.py", "observer/first.py", "observer/second.py"):
            with self.subTest(stage=source):
                shutil.copy(TRANSFER / source, self.script)
                subprocess.run(
                    [
                        sys.executable,
                        "-ISB",
                        "-c",
                        (
                            'from runpy import run_path; trays = run_path("garden.py")["seed_trays"]; '
                            "assert [trays(n) for n in (0, 12, 13)] == [0, 1, 2]"
                        ),
                    ],
                    cwd=self.project,
                    check=True,
                    timeout=10,
                )
                self.assertEqual(self.cli("13").stdout.strip(), "2")
                if source != "garden.py":
                    for flowers, expected in (("5", "1"), ("6", "2")):
                        self.assertEqual(
                            self.cli("7", "--flowers", flowers).stdout.strip(), expected
                        )
                self.check_form(source)

    def check_form(self, source):
        with server(self.project, "seed_trays") as host:
            _, cookie, form = request(host)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', form)[1]

            def submit(expected, **values):
                status, _, page = request(
                    host,
                    dict(values, _hug_csrf=token),
                    Cookie=cookie.split(";")[0],
                )
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', page)

            submit(2, herbs=13)
            if source != "garden.py":
                submit(1, herbs=7, flowers=5)
                submit(2, herbs=7, flowers=6)
            if source == "observer/second.py":
                self.assertIn('value="small"', form)
                self.assertIn('value="large"', form)
                self.assertIn('name="separate"', form)
                submit(1, herbs=13, flowers=11, tray="large")
                submit(2, herbs=13, flowers=11, tray="large", separate="true")

    def test_reject_wrong_size_before_dispatch_then_recover(self):
        answer = (TRANSFER / "observer/second.py").read_text(encoding="utf-8")
        # Count real handler entries in a disposable observer copy only.
        self.script.write_text(
            answer.replace(
                "    capacity =",
                '    with open("calls", "a") as f: f.write("!")\n    capacity =',
            ),
            encoding="utf-8",
        )
        self.assertIn("{small,large}", self.cli("--help").stdout)
        original = ("13", "--flowers", "11", "--tray")
        invalid = self.cli(*original, "medium", code=2)
        self.assertFalse(invalid.stdout)
        self.assertIn("small, large", invalid.stderr)
        calls = self.project / "calls"
        self.assertFalse(calls.exists())
        self.assertEqual(self.cli(*original, "large").stdout.strip(), "1")
        self.assertEqual(self.cli(*original, "large", "--separate").stdout.strip(), "2")
        self.assertEqual(calls.read_text(), "!!")

    def test_manual_contains_worked_examples_but_no_transfer_solution(self):
        manual = self.root / "manual"
        subprocess.run(
            [HUG, "docs", "--manual", "--build", manual],
            cwd=self.project,
            check=True,
            timeout=30,
        )
        self.assertEqual(list(self.project.iterdir()), [])
        index = (manual / "_hug/index.js").read_bytes()
        self.assertIn(b"calculate_shipping", index)
        self.assertIn(b"create_post", index)
        for path in manual.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"seed_trays", path.read_bytes(), path)

    @unittest.skipUnless(os.getenv("HUG_TRIAL_WHEEL"), "requires a trusted local wheel")
    def test_no_transfer_files_in_blank_kit(self):
        wheel = Path(os.environ["HUG_TRIAL_WHEEL"]).resolve()
        output = self.root / "trial.zip"
        subprocess.run(
            [sys.executable, "-IB", KIT / "prepare.py", wheel, output],
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=30,
        )
        with ZipFile(output) as kit:
            self.assertEqual(
                set(kit.namelist()),
                {"project/", "quickstart.md", "wheelhouse/" + wheel.name},
            )
            self.assertNotIn(b"seed_trays", kit.read("quickstart.md"))
            with (
                kit.open("wheelhouse/" + wheel.name) as stream,
                ZipFile(stream) as payload,
            ):
                self.assertFalse(
                    any("transfer/" in path for path in payload.namelist())
                )
                self.assertFalse(
                    any(
                        b"seed_trays" in payload.read(path)
                        for path in payload.namelist()
                    )
                )
