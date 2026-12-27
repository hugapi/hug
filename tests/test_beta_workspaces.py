"""Pin new on-demand demos to the issuing shell, never a working project."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from test_beta_launcher import BETA, WHEELS, receipt


@unittest.skipUnless(sys.platform == "linux", "Linux beta launcher")
class Workspaces(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.root / "home with spaces"
        self.projects = self.home / "projects"
        self.slot = self.stage("a", initial=True)

    def stage(self, revision, *, initial=False, samples=True, corrupt=False):
        artifacts = self.root / revision
        report = receipt(artifacts, revision)
        wheels = artifacts / "apps"
        flutter = "hug_flutter-0.1.0a1-py3-none-linux_x86_64.whl"
        (wheels / flutter).write_bytes(b"flutter")
        for name in WHEELS[2:]:
            del report["previews"]["wheels"][name]
        report["previews"]["wheels"][flutter] = hashlib.sha256(b"flutter").hexdigest()
        archive = (artifacts if initial else wheels) / "hug-3.0.0a2.tar.gz"
        if samples:
            with tarfile.open(archive, "w:gz") as tar:
                for path in [
                    "workshop_records/file.py",
                    "workshop_team/app.py",
                    "workshop_schedule/file.py",
                    "workshop_schedule/hug.layout.toml",
                    "workshop_schedule/schedule.sqlite3",
                    "workshop_team/workshop.sqlite3",
                    "workshop_team/.env",
                    "../escape",
                ]:
                    entry = tarfile.TarInfo("hug-3.0.0a2/examples/" + path)
                    data = f'raise AssertionError("{revision}/{path}")'.encode()
                    entry.size = len(data)
                    tar.addfile(entry, io.BytesIO(data))
            report["candidate"]["sdist"] = {
                "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "name": archive.name,
            }
            if corrupt:
                archive.write_text("wrong")
        original = artifacts / "report.json"
        original.write_text(json.dumps(report))
        stage = subprocess.run(
            [
                sys.executable,
                "-IB",
                BETA / "stage.py",
                *(["--init", "--sample-archive", archive] if initial else []),
                self.home,
                original,
                wheels,
            ],
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
        )
        if corrupt:
            self.assertNotEqual(stage.returncode, 0)
            return
        self.assertEqual(stage.returncode, 0, stage.stderr)
        self.assertEqual(json.loads((self.home / "next.json").read_bytes()), report)
        # Simulate a verified pair without installing mock binaries.
        slot = self.home / "versions" / ("pair-" + revision)
        slot.mkdir()
        (slot / "pair.json").write_text(json.dumps(report))
        (self.home / "active.json").write_text(
            json.dumps({"current": slot.name, "previous": None})
        )
        return slot

    def new(self, kind, slot=None, *, fails=False):
        env = {"PATH": os.defpath}
        if slot:
            env.update(HUG_BETA_HOME=str(self.home), VIRTUAL_ENV=str(slot))
        result = subprocess.run(
            [sys.executable, "-IB", self.home / "start", "new", kind],
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        if fails:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = Path(result.stdout.strip())
        self.assertEqual(folder.parent, self.projects)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        return folder

    def test_on_demand_copies_and_pinned_shell_across_switch(self):
        self.assertFalse(list(self.projects.glob("records-*")))
        first = self.new("records")
        self.assertEqual([p.name for p in first.iterdir()], ["file.py"])
        (first / "file.py").write_text("personal edit")
        (first / "workshop.sqlite3").write_bytes(b"local history")
        self.stage("b")
        for slot, revision in [(None, "b"), (self.slot, "a")]:
            second = self.new("records", slot)
            self.assertIn(
                f"{revision}/workshop_records", (second / "file.py").read_text()
            )
            self.assertFalse((second / "workshop.sqlite3").exists())
            schedule = self.new("schedule", slot)
            self.assertEqual(
                {f.name for f in schedule.iterdir()}, {"file.py", "hug.layout.toml"}
            )
            for f in schedule.iterdir():
                self.assertIn(f"{revision}/workshop_schedule/{f.name}", f.read_text())
            team = self.new("team", slot)
            self.assertEqual([p.name for p in team.iterdir()], ["app.py"])
            self.assertIn(f"{revision}/workshop_team", (team / "app.py").read_text())
        self.assertEqual((first / "file.py").read_text(), "personal edit")
        self.assertEqual((first / "workshop.sqlite3").read_bytes(), b"local history")
        self.assertEqual(list(self.new("blank").iterdir()), [])

    def test_missing_or_changed_archive_does_not_overwrite_or_block_rollback(self):
        prior = (self.home / "next.json").read_bytes()
        self.stage("c", corrupt=True)
        self.assertEqual((self.home / "next.json").read_bytes(), prior)
        self.stage("d", samples=False)
        self.new("records", fails=True)
        self.assertEqual(list(self.new("blank").iterdir()), [])
        self.new("team", self.slot)
        (archive,) = self.home.glob("packages/*/*.tar.gz")
        archive.write_bytes(b"changed")
        before = set(self.projects.iterdir())
        self.new("records", self.slot, fails=True)
        self.new("../other", fails=True)
        self.assertEqual(before, set(self.projects.iterdir()))

    def test_no_writes_through_links_or_unrelated_slot(self):
        self.new("team", self.root, fails=True)
        personal = self.root / "other"
        self.projects.rename(personal)
        self.projects.symlink_to(personal)
        before = set(personal.iterdir())
        self.new("records", fails=True)
        self.new("blank", fails=True)
        self.assertEqual(before, set(personal.iterdir()))

    @unittest.skipUnless(
        Path("/usr/bin/python3.12").exists(), "requires installed launcher interpreter"
    )
    def test_shell_helper_enters_the_copy_and_never_executes_it(self):
        binaries = self.slot / "bin"
        binaries.mkdir()
        (binaries / "hug").symlink_to("/bin/true")
        run = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-c",
                'source "$HUG_BETA_HOME/shell.bash"; hug-try records && test -f file.py && hug-try team && test -f app.py && hug-try blank && pwd',
            ],
            cwd=self.projects / "shipping",
            env={
                "PATH": os.defpath,
                "HUG_BETA_HOME": str(self.home),
                "VIRTUAL_ENV": str(self.slot),
                "HUG_BETA_VERSION": "Test",
                "HUG_APP_RENDERER": "flutter",
            },
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.count("Return later with cd "), 3)
        self.assertIn("hug web --no-open --sign-in app.py", run.stdout)
        self.assertTrue(Path(run.stdout.splitlines()[-1]).name.startswith("blank-"))
