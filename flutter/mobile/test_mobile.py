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


class Build(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.lib = self.root / "lib/python3.15"
        self.lib.mkdir(parents=True)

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
