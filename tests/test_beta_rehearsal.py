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

    def legacy_home(self):
        home = self.root / "private beta"
        home.mkdir(mode=0o700)
        (home / "packages").mkdir()
        slot = home / "versions/pair-old"
        slot.mkdir(parents=True)
        (slot / "pair.json").write_text(json.dumps(self.source()))
        (home / "active.json").write_text('{"current":"pair-old","previous":null}')
        (home / "switch.lock").touch()
        helper = runpy.run_path(str(HERE / "refresh_launcher.py"))
        old = {"start": b"old launcher", "shell.bash": b"old shell"}
        for name, original in old.items():
            (home / name).write_bytes(original)
            helper["BEFORE"][name] = {hashlib.sha256(original).hexdigest()}
        return home, helper["refresh"], old

    def test_script_refresh_checks_both_files_before_writing_either(self):
        home, refresh, old = self.legacy_home()
        custom = home / "shell.bash"
        custom.write_bytes(b"custom shell")
        with self.assertRaisesRegex(ValueError, "customized"):
            refresh(home, "apply")
        custom.unlink()
        custom.symlink_to(home / "start")
        with self.assertRaisesRegex(ValueError, "regular"):
            refresh(home, "apply")
        self.assertEqual((home / "start").read_bytes(), old["start"])
        self.assertFalse((home / "start.before-hug-try").exists())

    def test_script_refresh_does_not_replace_backups_or_restore_over_edits(self):
        home, refresh, old = self.legacy_home()
        backup = home / "shell.bash.before-hug-try"
        backup.write_bytes(b"do not replace")
        with self.assertRaisesRegex(ValueError, "backup"):
            refresh(home, "apply")
        self.assertEqual(backup.read_bytes(), b"do not replace")
        self.assertEqual((home / "start").read_bytes(), old["start"])
        backup.unlink()
        refresh(home, "apply")
        (home / "start").write_bytes(b"custom launcher")
        with self.assertRaisesRegex(ValueError, "customized"):
            refresh(home, "restore")
        self.assertEqual(
            (home / "shell.bash").read_bytes(), (HERE / "shell.bash").read_bytes()
        )

    def test_script_refresh_and_restore_resume_after_interrupted_replace(self):
        home, refresh, old = self.legacy_home()
        editor = tools["sentinel"](home)
        replace = os.replace

        def interrupt(source, dest):
            if dest.name == "shell.bash":
                raise OSError("interrupted")
            replace(source, dest)

        self.assertEqual(refresh(home), ["start", "shell.bash"])
        for name, original in old.items():
            self.assertEqual((home / name).read_bytes(), original)
        with (
            patch("os.replace", interrupt),
            self.assertRaisesRegex(OSError, "interrupted"),
        ):
            refresh(home, "apply")
        self.assertEqual(refresh(home, "apply"), ["shell.bash"])
        self.assertEqual(refresh(home, "apply"), [])
        self.assertTrue(os.access(home / "start", os.X_OK))
        self.assertEqual(refresh(home, "restore"), ["shell.bash", "start"])
        self.assertEqual(refresh(home, "restore"), [])
        for name, original in old.items():
            self.assertEqual((home / name).read_bytes(), original)
            self.assertEqual((home / f"{name}.before-hug-try").read_bytes(), original)
        for asset, data in editor.items():
            self.assertEqual(asset.read_bytes(), data)

    def test_script_refresh_requires_private_initialized_home_and_active_pair(self):
        home, refresh, old = self.legacy_home()
        home.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private"):
            refresh(home, "apply")
        home.chmod(0o700)
        (home / "active.json").write_text('{"current":"../outside"}')
        with self.assertRaisesRegex(ValueError, "active"):
            refresh(home, "apply")
        self.assertEqual((home / "start").read_bytes(), old["start"])
