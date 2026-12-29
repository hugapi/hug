"""Exercise the private launcher with disposable clients and no Flutter SDK."""

import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_beta_launcher import BETA
from test_beta_launcher import receipt as packaged_receipt


def receipt(folder, revision):
    # Historical stand-alone preview installations predate the renderer wheel.
    report = packaged_receipt(folder, revision)
    wheels = report["previews"]["wheels"]
    del wheels[next(name for name in wheels if name.startswith("hug_flutter-"))]
    return report


ECHO = "import json, sys\nprint(json.dumps([__file__.split('/')[-1], *sys.argv[1:]]))\n"


@unittest.skipUnless(sys.platform == "linux", "Private beta is Linux-only")
class Preview(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="preview "))
        ).resolve()
        self.home = self.root / "private"
        self.home.mkdir(mode=0o700)
        self.tools = self.root / "tools/beta"
        self.tools.mkdir(parents=True)
        for name in (
            "install_preview.py",
            "launcher.py",
            "dispatch.py",
            "preview.bash",
        ):
            shutil.copyfile(BETA / name, self.tools / name)
        self.start = self.home / "start"
        shutil.copyfile(BETA / "launcher.py", self.start)
        (self.home / "switch.lock").touch()
        (self.home / "packages").mkdir()
        self.slot = self.home / "versions/pair-test"
        (self.slot / "bin").mkdir(parents=True)
        (self.slot / "bin/python").symlink_to(sys.executable)
        self.pair = self.slot / "pair.json"
        report = receipt(self.root / "wheels", "a")
        report["declared_commits"] = {
            "core": "2ee3b78254dc9fde2637f3b61b3874c1e60f5f5e",
            "studio": "ec223895f3ab8b89040f9c8e017dcd8f91104fc3",
        }
        self.pair.write_text(json.dumps(report))
        shutil.copyfile(self.pair, self.home / "next.json")
        (self.home / "active.json").write_text(
            json.dumps({"current": self.slot.name, "previous": None})
        )
        self.selection = self.home / "flutter.json"
        self.studio = self.root / "studio"
        for name in (
            "flutter/runtime.py",
            "flutter/build/web/index.html",
            "flutter/build/linux/x64/release/bundle/hug_flutter",
            "studio/launch.py",
            "studio/web_host.py",
            "studio/linux/hug_studio_flutter",
            "studio/web/index.html",
        ):
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(ECHO)
            if path.name in {"hug_flutter", "hug_studio_flutter"}:
                path.chmod(0o700)

    def invoke(self, *args, fail=False):
        result = subprocess.run(
            [sys.executable, "-IB", *args],
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def install(self, *args, fail=False):
        return self.invoke(
            self.tools / "install_preview.py", self.home, self.studio, *args, fail=fail
        )

    def test_explicit_routes_preserve_arguments_and_refuse_unavailable_preview(self):
        routes = [
            (["ui", "--flutter"], ["runtime.py"]),
            (["web", "--flutter", "--no-open"], ["runtime.py", "--web", "--no-open"]),
            (["design", "--flutter"], ["launch.py"]),
            (["design", "--web", "--flutter"], ["launch.py", "--web"]),
        ]
        target = "my file.py:example"
        self.install()
        for args, expected in routes:
            with self.subTest(args=args):
                actual = self.invoke(self.start, "hug", *args, target)
                self.assertEqual(json.loads(actual), [*expected, target])
        self.assertIn(
            "hug web --flutter",
            self.invoke(
                self.start, "hug", "ui", "--flutter", "--web", target, fail=True
            ),
        )
        self.pair.write_text(self.pair.read_text() + "\n")
        self.assertNotIn("Flutter preview", self.invoke(self.start, "status"))
        for args, _ in routes:
            with self.subTest(args=args):
                error = self.invoke(self.start, "hug", *args, target, fail=True)
                self.assertIn("Flutter preview unavailable", error)

    def test_installer_keeps_edits_and_previous_selection_on_failure(self):
        draft = self.home / "projects/blank/file.py"
        draft.parent.mkdir(parents=True)
        draft.write_text("# local edit")
        selected, digest = self.install().split()
        before = self.selection.read_bytes()
        self.install("--verified-sha256", digest)
        (self.studio / "web/index.html").write_text("later build")
        self.assertIn("differ", self.install("--verified-sha256", digest, fail=True))
        (self.studio / "web/index.html").write_text(ECHO)
        (self.home / selected / "app/runtime.py").write_text("# changed after install")
        self.assertIn("changed", self.install("--verified-sha256", digest, fail=True))
        self.assertEqual(self.selection.read_bytes(), before)
        self.assertEqual(draft.read_text(), "# local edit")

    def test_missing_program_does_not_fall_back_to_another_renderer(self):
        selected, _ = self.install().split()
        program = self.home / selected / "app/runtime.py"
        program.rename(program.with_suffix(".old"))
        error = self.invoke(self.start, "hug", "web", "--flutter", "file.py", fail=True)
        self.assertIn("Flutter preview unavailable", error)

    def test_approved_next_pair_and_rollback_keep_independent_previews(self):
        original, _ = self.install().split()
        old_selection = self.selection.read_bytes()
        state = self.home / "active.json"
        before = state.read_bytes()
        wheels = self.root / "other"
        report = receipt(wheels, "b")
        for name, sha in report["previews"]["wheels"].items():
            folder = self.home / "packages" / sha
            folder.mkdir()
            shutil.copy(wheels / "apps" / name, folder)
        data = json.dumps(report, indent=2).encode()
        (self.home / "next.json").write_bytes(data)
        pin = hashlib.sha256(data).hexdigest()
        (self.studio / "web/index.html").write_text("another studio")
        self.assertIn("digest", self.install("--next-sha256", "0" * 64, fail=True))
        new, manifest = self.install("--next-sha256", pin).split()
        self.assertNotEqual(new, original)
        self.install("--next-sha256", pin, "--verified-sha256", manifest)
        self.assertEqual(self.selection.read_bytes(), old_selection)
        self.assertEqual(state.read_bytes(), before)
        self.assertIn(original, self.invoke(self.start, "status"))
        switch = runpy.run_path(str(self.start))["switch"]
        with patch.dict(switch.__globals__, test=Mock()), patch("builtins.print"):
            page = self.home / new / "studio/web/index.html"
            page.write_text("changed after testing")
            with self.assertRaisesRegex(ValueError, "Changed paired"):
                switch("update")
            self.assertEqual(state.read_bytes(), before)
            page.write_text("another studio")
            switch("update")
            self.assertIn(new, self.invoke(self.start, "status"))
            switch("rollback")
            self.assertIn(original, self.invoke(self.start, "status"))
            switch("rollback")
            self.assertIn(new, self.invoke(self.start, "status"))

    def test_launcher_upgrade_needs_verified_bundle_and_preserves_backup(self):
        _, manifest = self.install().split()
        prior = b"previous launcher"
        self.start.write_bytes(prior)
        install = runpy.run_path(str(self.tools / "install_preview.py"))["stage"]
        migrations = {hashlib.sha256(prior).hexdigest(): "start.before-paired-flutter"}
        with (
            patch.dict(install.__globals__, BACKUPS=migrations),
            patch("builtins.print"),
        ):
            with self.assertRaisesRegex(ValueError, "verified-sha256"):
                install(self.home, self.studio, None, None)
            with self.assertRaisesRegex(ValueError, "differ"):
                install(self.home, self.studio, "0" * 64, None)
            self.assertEqual(self.start.read_bytes(), prior)
            install(self.home, self.studio, manifest, None)
        self.assertEqual(
            (self.home / "start.before-paired-flutter").read_bytes(), prior
        )
        self.assertEqual(self.start.read_bytes(), (BETA / "launcher.py").read_bytes())

    def test_preview_completion_uses_the_installed_source_only_completer(self):
        default = Path(sysconfig.get_path("scripts")) / "hug"
        binary = Path(os.environ.get("HUG_BIN", default)).resolve()
        if not binary.is_file():
            self.skipTest("Requires the installed Hug CLI or HUG_BIN")
        (self.slot / "bin/hug").symlink_to(binary)
        shutil.copyfile(BETA / "shell.bash", self.home / "shell.bash")
        selected, _ = self.install().split()
        (self.root / "file.py").write_text(
            "from pathlib import Path\nPath('imported').touch()\n"
            "def calculate_shipping(weight: float): return weight\n"
            "def _calculate_hidden(): pass\n"
        )
        script = r"""
source "$HUG_FLUTTER_PREVIEW/preview.bash" >/dev/null
[[ $(complete -p hug) == 'complete -F _hug_preview_complete hug' ]] || exit 1
check() {
    local expected=$1
    shift
    COMP_WORDS=(hug "$@")
    COMP_CWORD=$#
    _hug_preview_complete
    [[ ${COMPREPLY[*]} == "$expected" &&
       ${COMP_WORDS[*]} == "hug $*" && $COMP_CWORD == "$#" ]] ||
        { echo "For $* expected $expected, got ${COMPREPLY[*]}"; exit 1; }
}
check --flutter ui --fl
check --flutter design --web --flu
check --flutter web --fl
check calculate_shipping ui --flutter cal
check calculate_shipping web --flutter --no-open cal
check calculate_shipping design --web --flutter cal
check calculate_shipping design --flutter --web cal
check --no-open web --flutter --no
check '' ui --flutter --n
check '' ui --flutter _calc
check '' web --flutter --fl
check '' ui calculate_shipping --fl
check '' web --flutter '$(touch injected)'
check calculate_shipping run cal
"""
        result = subprocess.run(
            ["/bin/bash", "--noprofile", "--norc", "-c", script],
            cwd=self.root,
            env={
                "PATH": f"{self.slot}/bin:/usr/bin:/bin",
                "HUG_BETA_HOME": str(self.home),
                "HUG_FLUTTER_PREVIEW": str(self.home / selected),
                "VIRTUAL_ENV": str(self.slot),
            },
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in ("imported", "injected"):
            self.assertFalse((self.root / name).exists())

    def test_preview_script_keeps_conventional_commands_and_guide(self):
        selected, _ = self.install().split()
        (self.home / "shell.bash").write_text("# test shell")
        hug = self.slot / "bin/hug"
        hug.write_text('#!/bin/sh\nprintf "ordinary %s\\n" "$*"\n')
        hug.chmod(0o700)
        preview = self.home / selected
        result = subprocess.run(
            [
                "/bin/bash",
                "--noprofile",
                "--norc",
                "-c",
                (
                    'source "$HUG_FLUTTER_PREVIEW/preview.bash" && hug-offline && '
                    'hug ui "my file.py" && hug design --web --flutter "my file.py"'
                ),
            ],
            env={
                "PATH": "/usr/bin:/bin",
                "HUG_BETA_HOME": str(self.home),
                "HUG_FLUTTER_PREVIEW": str(preview),
                "VIRTUAL_ENV": str(self.slot),
            },
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertIn("cd ../blank", result.stdout)
        self.assertIn("ordinary ui my file.py", result.stdout)
        self.assertEqual(
            json.loads(result.stdout.splitlines()[-1]),
            ["launch.py", "--web", "my file.py"],
        )
