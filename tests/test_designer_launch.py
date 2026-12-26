"""Exercise the optional designer handoff without a browser or package downloads."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path

import hug
from hug import _native
from test_runtime import HUG

TAG = f"{_native.version()}+protocol.{_native.PROTOCOL}"

EDITOR = """import json, os, sys
assert sys.flags.isolated
assert __name__ == "__main__"
print(json.dumps(sys.argv[1:]))
sys.exit(int(os.environ.get("MOCK_EXIT", "0")))
"""


class DesignerLaunchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hug studio ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        # No pip, network, system packages or dependency on a real editor.
        self.environment = Path(tmp.name) / "editor"
        venv.create(self.environment, with_pip=False)
        self.python = self.environment / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python"
        )
        site = subprocess.check_output(
            [
                self.python,
                "-I",
                "-c",
                "import sysconfig; print(sysconfig.get_path('purelib'))",
            ],
            text=True,
        ).strip()
        self.adapter = Path(site) / "hug"
        shutil.copytree(
            Path(hug.__file__).parent,
            self.adapter,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        self.package = Path(site) / "hug_studio"
        self.package.mkdir()
        self.marker = self.package / "__init__.py"
        self.marker.write_text(f"PROTOCOL_HANDOFF = 1\nPROTOCOL_TAG = {TAG!r}\n")
        self.editor = self.package / "__main__.py"
        self.editor.write_text(EDITOR)
        self.env = dict(
            os.environ,
            HUG_PYTHON=str(self.python),
            VIRTUAL_ENV=str(self.root / "wrong"),
            PYTHONPATH=str(self.root),
            MOCK_EXIT="0",
        )
        self.source = self.root / "quote.py"
        trap = 'open("imported", "w").close()\nraise RuntimeError("imported")\n'
        self.source.write_text(
            trap
            + "__all__ = ['quote', '_private']\n"
            + "def quote(weight: float): return weight\n"
            + "def hidden(): pass\n"
            + "def _private(): pass\n"
        )
        (self.root / "hug_studio.py").write_text(trap)

    def test_explicit_library_overrides_the_project_function_picker(self):
        args = json.loads(
            self.launch(
                "--library", "quote.quote", "--library-root", str(self.root)
            ).stdout
        )
        self.assertEqual(args[2:5], ["--library", "quote.quote", "--library-root"])
        self.assert_path(args[5], self.root)
        self.assertEqual(args[6:8], ["--library-kind", "project"])
        self.launch("--library", code=2)

    def test_library_identity_is_explicit_without_importing(self):
        (self.root / "parcel").mkdir()
        (self.root / "parcel" / "__init__.py").write_text("from .rates import quote")
        (self.root / "parcel" / "rates.py").write_text(self.source.read_text())
        for args, host in [((), "--native"), (("--web",), "--web")]:
            with self.subTest(host=host):
                actual = json.loads(self.launch(*args, "parcel.quote").stdout)
                self.assertEqual(actual[0], "--project")
                self.assertEqual(Path(actual[1]).resolve(), self.root.resolve())
                self.assertEqual(
                    actual[2:5], ["--library", "parcel.quote", "--library-root"]
                )
                self.assertEqual(Path(actual[5]).resolve(), self.root.resolve())
                self.assertEqual(actual[6:9], ["--library-kind", "project", "--hug"])
                self.assertEqual(actual[10:], ["--hug-protocol", TAG, host])
        self.launch("parcel.missing", code=2)

    def launch(self, *args, code=0):
        result = subprocess.run(
            [HUG, "design", *args],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(result.returncode, code, result)
        return result

    def assert_path(self, text, expected):
        path = Path(text)
        self.assertTrue(path.is_absolute())
        self.assertTrue(path.samefile(expected))

    def test_explicit_interface_handoff(self):
        default = json.loads(self.launch("quote").stdout)
        self.assertEqual(default[-1], "--native")
        self.assertEqual(json.loads(self.launch("quote", "--native").stdout), default)
        self.assertEqual(
            json.loads(self.launch("--web", "quote").stdout), [*default[:-1], "--web"]
        )
        for flag in ("--native", "--web", "--no-open"):
            self.launch("--native", "quote", flag, code=2)

    def test_public_function_handoff_and_exit(self):
        self.env["MOCK_EXIT"] = "17"
        for target in ("quote", "quote.quote", "quote.py:quote"):
            with self.subTest(target=target):
                args = json.loads(self.launch(target, "--no-open", code=17).stdout)
                self.assertEqual(args[0], "--source")
                self.assert_path(args[1], self.source)
                self.assertEqual(args[2:5], ["--function", "quote", "--hug"])
                self.assert_path(args[5], HUG)
                self.assertEqual(
                    args[6:], ["--hug-protocol", TAG, "--web", "--no-open"]
                )

    def test_project_uses_active_environment_without_a_function(self):
        del self.env["HUG_PYTHON"]
        self.env["VIRTUAL_ENV"] = str(self.environment)
        self.source.unlink()
        for options in ((), (".",), ("--no-open",)):
            with self.subTest(options=options):
                args = json.loads(self.launch(*options).stdout)
                self.assertEqual(args[0], "--project")
                self.assert_path(args[1], self.root)
                self.assertEqual(args[2], "--hug")
                self.assert_path(args[3], HUG)
                self.assertEqual(args[4:6], ["--hug-protocol", TAG])
                self.assertEqual(
                    args[6:],
                    ["--web", "--no-open"] if "--no-open" in options else ["--native"],
                )

    def test_file_picker_uses_only_the_selected_file(self):
        folder = self.root / "shipping tools"
        folder.mkdir()
        source = folder / "costs.py"
        original = self.source.read_text().replace("'_private'", "'hidden'")
        source.write_text(original)
        (self.root / "unrelated.py").write_text("def broken(")
        for target, selected in (
            ("quote.py", self.source),
            ("./shipping tools/costs.py", source),
            (str(source.resolve()), source),
        ):
            with self.subTest(target=target):
                args = json.loads(self.launch("--no-open", target).stdout)
                self.assertEqual(args[0], "--source")
                self.assert_path(args[1], selected)
                self.assertEqual(args[2], "--hug")
                self.assert_path(args[3], HUG)
                self.assertEqual(
                    args[4:], ["--hug-protocol", TAG, "--web", "--no-open"]
                )
        self.assertEqual(source.read_text(), original)
        self.assertEqual(list(folder.iterdir()), [source])

    @unittest.skipUnless(os.name == "nt", "Windows path spelling")
    def test_picker_accepts_resolved_file_with_different_cwd_spelling(self):
        selected = self.source.resolve()
        self.root = self.root.with_name("PROJECT")
        if not self.root.is_dir():
            self.skipTest("This Windows directory is case-sensitive")
        args = json.loads(self.launch("--no-open", str(selected)).stdout)
        self.assert_path(args[1], selected)
        self.assertTrue(args[1].startswith("\\\\?\\"), args[1])
        self.assert_rejected_file(selected.parent / ".." / "project" / "quote.py")

    def assert_rejected_file(self, path):
        for target in (path, f"{path}:quote"):
            with self.subTest(target=target):
                result = self.launch(target, code=2)
                self.assertIn("inside the project", result.stderr)
                self.assertNotIn("HUG_PYTHON", result.stderr)
                self.assertFalse(result.stdout)

    def test_picker_rejects_invalid_paths_before_editor_lookup(self):
        self.env["HUG_PYTHON"] = str(self.root / "missing")
        outside = self.root.parent / "outside.py"
        outside.write_bytes(self.source.read_bytes())
        (self.root / "directory.py").mkdir()
        for path in ("missing.py", "directory.py", "../outside.py", str(outside)):
            self.assert_rejected_file(path)

    def test_picker_rejects_linked_files_and_intermediate_directories(self):
        try:
            (self.root / "linked.py").symlink_to(self.source)
            (self.root / "alias").symlink_to(self.root, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Cannot create test symlinks: {error}")
        self.assert_rejected_file("linked.py")
        self.assert_rejected_file("alias/quote.py")
        self.assert_rejected_file(self.root.resolve() / "linked.py")
        self.assert_rejected_file(self.root.resolve() / "alias" / "quote.py")

    def test_rejects_old_designer_before_entry_point(self):
        self.marker.write_text("")
        result = self.launch("quote", code=2)
        self.assertFalse(result.stdout)
        self.assertIn("Reinstall matching", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_stale_studio_never_opens_an_editor_window(self):
        for tag in ("", "PROTOCOL_TAG = 'stale'"):
            self.marker.write_text(f"PROTOCOL_HANDOFF = 1\n{tag}\n")
            for backend in ("--web", "--native"):
                with self.subTest(tag=tag, backend=backend):
                    result = self.launch(backend, "quote", code=2)
                    self.assertFalse(result.stdout)
                    self.assertIn(TAG, result.stderr)
                    self.assertIn("Reinstall matching", result.stderr)

    def test_wrong_adapter_protocol_stops_before_importing_editor(self):
        self.marker.write_text('open("imported", "w").close()')
        worker = self.adapter / "_worker.py"
        with worker.open("a", encoding="utf-8") as stream:
            stream.write('\n_PROTOCOL = "0"\n')
        result = self.launch(".", code=2)
        self.assertFalse(result.stdout)
        self.assertIn("protocol 0", result.stderr)
        self.assertIn("HUG_PYTHON", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_missing_editor_ignores_project_shadow(self):
        self.package.rename(self.package.with_name("absent"))
        result = self.launch("quote", code=2)
        self.assertIn("hug studio", result.stderr)
        self.assertIn("hug_studio", result.stderr)
        self.assertIn("HUG_PYTHON", result.stderr)
        self.assertIn("hug web --preview", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_resolution_and_usage_errors_precede_interpreter_selection(self):
        self.env["HUG_PYTHON"] = str(self.root / "missing")
        (self.root / "other.py").write_text("def quote(): pass\n")
        ambiguous = self.launch("quote", code=2)
        for name in ("other.py:quote", "quote.py:quote"):
            self.assertIn(name, ambiguous.stderr)
        for target in ("quote.py:_private", "quote.py:hidden"):
            self.assertIn("No matching function", self.launch(target, code=2).stderr)
        self.assertIn("hug design", self.launch("--help").stdout)
        for args in (("--unknown",), (".", "."), ("--no-open", "--no-open")):
            self.assertIn("hug design", self.launch(*args, code=2).stderr)
