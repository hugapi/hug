"""Host checks for offline build inputs. No SDK, signed artifact or device needed."""

import plistlib
import runpy
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
build = runpy.run_path(str(HERE / "build_offline.py"))
check = runpy.run_path(str(HERE / "check.py"))
correction = runpy.run_path(str(HERE / "check_correction.py"))
records = runpy.run_path(str(HERE / "check_records.py"))


class Correction(unittest.TestCase):
    def test_no_device_contact_outside_sandbox(self):
        with (
            patch.object(Path, "read_text", return_value="a\nb\nlo: 0\neth0: 0"),
            patch("subprocess.check_output") as command,
            self.assertRaisesRegex(RuntimeError, "loopback"),
        ):
            correction["check"]()
        command.assert_not_called()

    def test_records_require_isolated_emulator_before_force_stop(self):
        with (
            patch.object(Path, "read_text", return_value="a\nb\nlo: 0"),
            patch.object(Path, "exists", return_value=True),
            patch("subprocess.check_output") as command,
            self.assertRaisesRegex(RuntimeError, "USB"),
        ):
            records["check"]()
        command.assert_not_called()

    def test_records_check_matches_expected_utc_card(self):
        fields = ["Title\nHinge", "Station\nLathe", "Minutes\n15", "Remind\nYes"]
        stamp = "2026-12-27 11:12:56.857222+00:00"
        created = "Created\n" + stamp
        self.assertEqual(records["timestamp"]([*fields, created]), stamp)
        for other in ([*fields, created, created], [*fields, created[:-6]], [created]):
            with self.assertRaises(RuntimeError):
                records["timestamp"](other)

    def test_unrelated_avd_refused_before_app_launch(self):
        with (
            patch.object(Path, "read_text", return_value="a\nb\nlo: 0"),
            patch.object(Path, "exists", return_value=False),
            patch(
                "subprocess.check_output",
                side_effect=[
                    "List of devices attached\nemulator-5554\tdevice",
                    "1",
                    "other",
                ],
            ) as command,
            self.assertRaisesRegex(RuntimeError, "offline_35"),
        ):
            correction["check"]()
        self.assertEqual(command.call_count, 3)
        self.assertEqual(command.call_args.args[0][-1], "ro.boot.qemu.avd_name")

    def test_only_synthetic_single_row(self):
        sample = "Recent\nEntry\n1\nRevision\n2\nLocal Time\n12:00\nTask\nSand\nQuantity\n4\nNote\nBirch"
        row = correction["row"]
        self.assertEqual(row([{"content-desc": sample}]), (2, "12:00", 4))
        for other in [sample.replace("Birch", "Other"), sample + "\n" + sample]:
            with self.assertRaisesRegex(RuntimeError, "synthetic"):
                row([{"content-desc": other}])


class Build(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.lib = self.root / "lib/python3.15"
        self.lib.mkdir(parents=True)

    def test_source_archive_is_not_a_mobile_sdk(self):
        application = build["application"]
        with (
            patch.dict(application.__globals__, HERE=self.root),
            patch("subprocess.run") as command,
            self.assertRaisesRegex(ValueError, "complete trusted Hug checkout"),
        ):
            application("app", b"", ["f"], self.root / "trial", None, 1)
        command.assert_not_called()

    def test_offline_abi_and_nested_output(self):
        library = self.lib.parent / "libpython3.15.so"
        sdk = self.root / "android/build-tools/36.0.0"
        sdk.mkdir(parents=True)
        for tool in ("aapt", "apksigner"):
            (sdk / tool).touch()
        application = build["application"]
        for machine, abi in ((62, "x86_64"), (183, "arm64-v8a")):
            library.write_bytes(b"\x7fELF\x02\x01" + bytes(12) + bytes([machine, 0]))
            target = self.root / "dist" / abi
            with (
                patch.dict(
                    "os.environ",
                    HUG_ANDROID_PYTHON=str(self.root),
                    ANDROID_HOME=str(self.root / "android"),
                ),
                patch("shutil.which", return_value="tool"),
                patch.dict(
                    application.__globals__, build=lambda *args, **kwargs: library
                ),
                patch(
                    "runpy.run_path",
                    return_value={
                        "check_android": lambda *args, expected=abi, **kwargs: (
                            self.assertEqual(kwargs["abi"], expected)
                        )
                    },
                ),
            ):
                application("app", b"def f(): pass", ["f"], target, None, 1)
                self.assertEqual(
                    (target / "app.apk").read_bytes(), library.read_bytes()
                )
                with self.assertRaisesRegex(ValueError, "matching"):
                    application(
                        "app",
                        b"",
                        ["f"],
                        target,
                        "android-x64" if machine == 183 else "android-arm64",
                        1,
                    )

    def test_only_framework_and_reviewed_source(self):
        (self.lib / "synthetic.py").write_text("raise RuntimeError('imported')")
        (self.lib / "example.sqlite3").write_bytes(b"private")
        (self.lib / "site-packages").mkdir()
        (self.lib / "site-packages/extra.py").touch()
        with ZipFile(BytesIO(), "w") as archive:
            build["package"](archive, self.root)
            self.assertIn("synthetic.py", archive.namelist())
            self.assertNotIn("site-packages/extra.py", archive.namelist())
            self.assertNotIn("example.sqlite3", archive.namelist())
            self.assertNotIn("hug/_desktop.py", archive.namelist())
            self.assertEqual(
                archive.read("workshop.py"),
                (HERE.parents[1] / "examples/workshop/journal/file.py").read_bytes(),
            )

    def test_records_contains_one_exact_reviewed_module(self):
        with ZipFile(BytesIO(), "w") as archive:
            build["package"](archive, self.root, "workshop_records")
            source = HERE.parents[1] / "examples/workshop_records/file.py"
            self.assertEqual(archive.read("workshop.py"), source.read_bytes())
            self.assertEqual(archive.namelist().count("workshop.py"), 1)
            self.assertFalse(
                any(path.endswith(".sqlite3") for path in archive.namelist())
            )
        self.assertNotEqual(
            build["EXAMPLES"]["journal"][1], build["EXAMPLES"]["workshop_records"][1]
        )

    def test_unknown_workshops_and_paths_refused_before_packaging(self):
        for name in ("unknown", "../workshop_records", str(self.root)):
            with ZipFile(BytesIO(), "w") as archive:
                with self.assertRaisesRegex(ValueError, "reviewed"):
                    build["package"](archive, self.root, name)
                self.assertEqual(archive.namelist(), [])

    def test_records_package_cannot_replace_journal(self):
        with (
            patch("subprocess.run"),
            patch(
                "subprocess.check_output",
                return_value="package: name='org.hugapi.workshop' versionCode='1'\nnative-code: 'x86_64'",
            ),
            self.assertRaisesRegex(ValueError, "application ID"),
        ):
            check["check_android"](self.root / "app.apk", self.root, "workshop_records")

    def test_linked_source_refused(self):
        (self.lib / "linked.py").symlink_to(HERE / "mobile_entry.py")
        with (
            ZipFile(BytesIO(), "w") as archive,
            self.assertRaisesRegex(ValueError, "linked Python"),
        ):
            build["package"](archive, self.root)

    def test_internet_permission_refused_after_manifest_merge(self):
        with (
            patch("subprocess.run"),
            patch(
                "subprocess.check_output",
                return_value="native-code: 'x86_64'\nuses-permission: name='android.permission.INTERNET'",
            ),
            self.assertRaisesRegex(ValueError, "INTERNET"),
        ):
            check["check_android"](self.root / "app.apk", self.root)

    def test_simulator_configuration(self):
        ios = self.root / "ios"
        for folder in ("Runner.xcworkspace", "Runner.xcodeproj", "Runner"):
            (ios / folder).mkdir(parents=True)
        (ios / "Runner.xcworkspace/contents.xcworkspacedata").write_text(
            '<Workspace><FileRef location="group:Runner.xcodeproj"/></Workspace>'
        )
        (ios / "Runner.xcodeproj/project.pbxproj").write_text(
            "PRODUCT_BUNDLE_IDENTIFIER = org.hugapi.hugFlutter;\n"
            "IPHONEOS_DEPLOYMENT_TARGET = 15.0;"
        )
        (self.root / "lib/main.dart").write_bytes(
            (HERE.parent / "lib/mobile.dart").read_bytes()
        )
        (self.root / "lib/loopback.dart").write_bytes(
            (HERE.parent / "lib/loopback.dart").read_bytes()
        )
        info = ios / "Runner/Info.plist"
        info.write_bytes(plistlib.dumps({}))
        check["check_ios"](self.root)
        info.write_bytes(
            plistlib.dumps({"NSAppTransportSecurity": {"NSAllowsArbitraryLoads": True}})
        )
        with self.assertRaisesRegex(ValueError, "unrestricted"):
            check["check_ios"](self.root)


if __name__ == "__main__":
    unittest.main()
