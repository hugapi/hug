"""Guard clean wheel builds and backend test discovery without compiling."""

import base64
import hashlib
import os
import runpy
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from packaging.tags import Tag
from setuptools import Distribution
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools_rust import build_rust

DESIGNER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DESIGNER / "tests"))
sys.path.insert(0, str(DESIGNER / "tools"))
from check_install import (
    runtime_suites,
    verify_editor,
    verify_source_paths,
    wheel_files,
)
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

    def test_matching_record_does_not_excuse_a_wrong_native_architecture(self):
        project = tomllib.loads((DESIGNER / "pyproject.toml").read_text("utf-8"))[
            "project"
        ]
        version = project["version"]
        tag = Tag("py3", "none", "win_amd64")
        stem = f"hug_studio-{version}"
        path = self.root / f"{stem}-{tag}.whl"
        info = f"{stem}.dist-info"
        script = f"{stem}.data/scripts/hug-studio.exe"
        metadata = [
            "Name: hug-studio",
            "License-Expression: MIT",
            "License-File: LICENSE",
            "License-File: THIRD_PARTY_NOTICES.txt",
            "Summary: hug studio, a local visual editor for hug 3",
            f"Version: {version}",
            f"Requires-Python: {project['requires-python']}",
            *(f"Requires-Dist: {dep}" for dep in project["dependencies"]),
            "Provides-Extra: native",
            'Requires-Dist: PySide6-Essentials<7,>=6.8; extra == "native"',
        ]
        # PE32+ fixture header only. This test never installs or runs it.
        pe = bytearray(154)
        pe[:2] = b"MZ"
        pe[60:64] = (128).to_bytes(4, "little")
        pe[128:132] = b"PE\0\0"
        pe[152:154] = b"\x0b\x02"
        for machine in (0x8664, 0xAA64):
            pe[132:134] = machine.to_bytes(2, "little")
            members = {
                script: bytes(pe),
                f"{info}/METADATA": "\n".join(metadata).encode(),
                f"{info}/WHEEL": f"Root-Is-Purelib: false\nTag: {tag}\n".encode(),
                f"{info}/licenses/LICENSE": (DESIGNER / "LICENSE").read_bytes(),
                f"{info}/licenses/THIRD_PARTY_NOTICES.txt": (
                    DESIGNER / "THIRD_PARTY_NOTICES.txt"
                ).read_bytes(),
            }
            for module in (
                "__init__",
                "__main__",
                "desktop",
                "canvas",
                "new_page",
                "success_choices",
                "sample_output",
                "layer_clipboard",
                "home",
                "native_checks",
                "keyboard_help",
                "workspace",
                "comparison",
                "presentation_repair",
                "layer_settings",
                "repair",
                "chooser",
                "section_edit",
                "section_extract",
                "sections",
                "page_actions",
                "site",
                "options",
                "insert",
                "new_function",
                "recovery",
                "session",
            ):
                name = f"hug_studio/{module}.py"
                members[name] = (DESIGNER / name).read_bytes()
            record = f"{info}/RECORD"
            rows = [f"{record},,\n"]
            with zipfile.ZipFile(path, "w") as wheel:
                for name, data in members.items():
                    digest = (
                        base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                        .decode()
                        .rstrip("=")
                    )
                    rows.append(f"{name},sha256={digest},{len(data)}\n")
                    wheel.writestr(name, data)
                wheel.writestr(record, "".join(rows))
            with (
                patch("check_install.sys_tags", return_value=[tag]),
                patch("check_install.SUFFIX", ".exe"),
            ):
                if machine == 0x8664:
                    self.assertEqual(str(verify_editor(path)), version)
                else:
                    with self.assertRaisesRegex(ValueError, "Architecture"):
                        verify_editor(path)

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
