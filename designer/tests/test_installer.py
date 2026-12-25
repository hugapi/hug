"""Guard clean wheel builds and backend test discovery without compiling."""

import os
import runpy
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from setuptools import Distribution
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools_rust import build_rust

DESIGNER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DESIGNER / "tests"))
sys.path.insert(0, str(DESIGNER / "tools"))
from check_install import runtime_suites, verify_source_paths, wheel_files
from test_runtime import environment


class Installer(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Wheel check "))
        )

    def test_subprocess_interpreter_is_text_and_preserves_the_selected_venv(self):
        windows = PureWindowsPath(r"C:\Users\RUNNER~1\Gui test\Démo\Scripts\python.exe")
        for executable in (windows, self.root / "bin" / "python", sys.executable):
            with self.subTest(executable=executable):
                env = environment(executable)
                self.assertIsInstance(env["HUG_PYTHON"], str)
                self.assertEqual(env["HUG_PYTHON"], str(executable))
        self.assertEqual(environment(None)["HUG_PYTHON"], "missing-interpreter")
        self.assertEqual(environment(None)["PATH"], "")

    def test_new_backend_suites_are_staged_separately(self):
        first = ["test_runtime.py", "test_layout_runtime.py"]
        more = ["test_actor_runtime.py", "test_future_runtime.py"]
        for name in (
            *more,
            *first,
            "test_signature_runtime.py",
            "test_editor.py",
            "test_trials.py",
        ):
            (self.root / name).touch()
        self.assertEqual(
            [file.name for file in runtime_suites(self.root)], first + more
        )

    def test_auditwheel_directory_entries_must_be_empty_parents(self):
        for directory, data in [("pkg/", b""), ("extra/", b""), ("pkg/", b"data")]:
            with (
                self.subTest(directory=directory, data=data),
                zipfile.ZipFile(self.root / "test.whl", "w") as wheel,
            ):
                wheel.writestr(directory, data)
                wheel.writestr("pkg/editor", b"binary")
                if directory == "pkg/" and not data:
                    self.assertEqual(wheel_files(wheel), {"pkg/editor"})
                else:
                    with self.assertRaisesRegex(ValueError, "wheel directory"):
                        wheel_files(wheel)

    def test_wheel_keeps_native_platform_without_python_abi(self):
        with patch("setuptools.setup") as setup:
            runpy.run_path(str(DESIGNER / "setup.py"))
        wheel = setup.call_args.kwargs["cmdclass"]["bdist_wheel"](Distribution())
        for system, platform in (("linux", "linux_x86_64"), ("win32", "win_amd64")):
            with (
                self.subTest(system=system),
                patch.object(sys, "platform", system),
                patch.object(
                    bdist_wheel, "get_tag", return_value=("cp312", "cp312", platform)
                ),
            ):
                self.assertEqual(wheel.get_tag(), ("py3", "none", platform))
        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(
                bdist_wheel,
                "get_tag",
                return_value=("cp312", "cp312", "macosx_11_0_universal2"),
            ),
            patch.object(
                wheel, "macos_tag", return_value="macosx_13_0_arm64"
            ) as native,
        ):
            self.assertEqual(wheel.get_tag(), ("py3", "none", "macosx_13_0_arm64"))
            native.assert_called_once_with("macosx_11_0_universal2")

    def test_editor_build_remaps_paths_and_restores_custom_flags_on_failure(self):
        with patch("setuptools.setup") as setup:
            runpy.run_path(str(DESIGNER / "setup.py"))
        builder = setup.call_args.kwargs["cmdclass"]["build_rust"](Distribution())
        cargo = self.root / "cargo home"
        target = self.root / "build target"
        key = "CARGO_ENCODED_RUSTFLAGS"
        flags = "-C\x1fcodegen-units=2"

        def compile_editor(_extension):
            args = os.environ[key].split("\x1f")
            self.assertIn(f"--remap-path-prefix={DESIGNER.parent}=hug", args)
            self.assertIn(f"--remap-path-prefix={cargo}=cargo", args)
            self.assertIn(f"--remap-path-prefix={target}=target", args)
            self.assertEqual(args[-2:], flags.split("\x1f"))
            raise RuntimeError("build failed")

        with (
            patch.dict(
                os.environ,
                {key: flags, "CARGO_HOME": str(cargo), "CARGO_TARGET_DIR": str(target)},
            ),
            patch.object(build_rust, "run_for_extension", side_effect=compile_editor),
        ):
            with self.assertRaisesRegex(RuntimeError, "build failed"):
                builder.run_for_extension(None)
            self.assertEqual(os.environ[key], flags)
            for path in (DESIGNER, target, cargo):
                with self.assertRaisesRegex(ValueError, "local source path"):
                    verify_source_paths(
                        str(path / "src/lib.rs").encode(), DESIGNER.parent
                    )


if __name__ == "__main__":
    unittest.main()
