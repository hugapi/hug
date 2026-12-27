"""Exercise staging inputs and the editor stand-in without changing a beta installation."""

import hashlib
import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "tools/beta"
tools = runpy.run_path(str(HERE / "rehearse.py"))
launcher = runpy.run_path(str(HERE / "launcher.py"))


class Rehearsal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.studio = self.root / "studio"
        self.trial = self.root / "trial"
        self.wheels = self.root / "links"

    def source(self):
        paths = {
            "hug": self.trial / "dist",
            "hug_flutter": self.trial / "renderer",
            "hug_studio": self.studio,
        }
        wheels = {}
        for name, directory in paths.items():
            directory.mkdir(parents=True)
            path = directory / f"{name}-1-py3-none-any.whl"
            path.write_bytes(name.encode())
            wheels[path.name] = launcher["digest"](path)
        wheel = next(iter(wheels))
        report = {
            "platform": "linux-x86_64",
            "protocol_upgrade_and_rollback": "passed",
            "declared_commits": {"core": "c" * 40, "studio": "d" * 40},
            "candidate": {
                "protocol": "28",
                "wheel": {"name": wheel, "sha256": wheels[wheel]},
            },
            "previews": {
                "protocol": "28",
                "web": "ready",
                "native": "ready",
                "wheels": wheels,
            },
        }
        return report

    def trial_links(self, report):
        path = self.trial / "verified.json"
        path.write_text(json.dumps(report))
        result = tools["flutter_trial"](self.trial, self.studio, self.wheels)
        self.assertEqual(path, result)
        self.assertEqual(json.loads(path.read_bytes()), report)

    def test_old_report_without_archive_still_assembles_only_its_triple(self):
        report = self.source()
        self.trial_links(report)
        self.assertEqual(
            {
                item.name: launcher["digest"](item.resolve())
                for item in self.wheels.iterdir()
            },
            report["previews"]["wheels"],
        )

    def test_pinned_archive_is_taken_from_the_selected_trial(self):
        report = self.source()
        name = "hug-1.tar.gz"
        (self.trial / "dist" / name).write_bytes(b"candidate")
        (self.studio / name).write_bytes(b"unrelated")
        report["candidate"]["sdist"] = {
            "name": name,
            "sha256": hashlib.sha256(b"candidate").hexdigest(),
        }
        self.trial_links(report)
        self.assertEqual((self.wheels / name).read_bytes(), b"candidate")

    def test_missing_optional_archive_does_not_block_a_rollback_pair(self):
        report = self.source()
        report["candidate"]["sdist"] = {"name": "hug-1.tar.gz", "sha256": "a" * 64}
        self.trial_links(report)
        self.assertEqual(
            {item.name for item in self.wheels.iterdir()},
            set(report["previews"]["wheels"]),
        )

    def test_unsafe_archive_path_is_rejected(self):
        report = self.source()
        report["candidate"]["sdist"] = {"name": "../hug-1.tar.gz", "sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "source archive"):
            self.trial_links(report)

    def test_stand_in_does_not_overwrite_existing_work(self):
        home = self.root / "private beta"
        draft = home / "projects/flutter-first/blank/draft.py"
        draft.parent.mkdir(parents=True)
        draft.write_text("untouched")
        with self.assertRaises(FileExistsError):
            tools["sentinel"](home)
        self.assertEqual(draft.read_text(), "untouched")

    def test_stand_in_checks_editor_files_before_launching(self):
        home = self.root / "private beta"
        files = tools["sentinel"](home)
        draft = home / "projects/flutter-first/blank/draft.py"
        draft.write_text("changed")
        with (
            patch("subprocess.Popen") as process,
            self.assertRaisesRegex(RuntimeError, "draft changed"),
        ):
            tools["check_editor"](home, {"PATH": os.defpath}, home, files)
        process.assert_not_called()
