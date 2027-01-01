"""Exercise renderer packaging without installing Flutter or executing a binary."""

import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from test_packaging_tags import elf

PACK = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools/build_flutter_wheel.py")
)


@unittest.skipUnless(os.name == "posix", "Linux runner permissions need POSIX modes")
class FlutterWheel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "out"
        self.app = self.root / "flutter"
        (self.root / "LICENSE").write_bytes(b"MIT")
        for name in ["runtime.py", *PACK["CLIENT"]]:
            path = self.app / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(elf(62) if name in PACK["NATIVE"] else b"fixture")
            if path.name == "version.json":
                path.write_text(
                    '{"package_name":"hug_flutter","version":"3.0.0-alpha.3"}'
                )
        self.runner = self.app / PACK["RUNNER"]
        self.runner.chmod(0o755)
        self.web = self.app / PACK["WEB"]
        self.bootstrap = self.web / "flutter_bootstrap.js"
        config = {
            "useLocalCanvasKit": True,
            "builds": [
                {
                    "renderer": "canvaskit",
                    "compileTarget": "dart2js",
                    "mainJsPath": "main.dart.js",
                },
                {},
            ],
        }
        self.bootstrap.write_text("_flutter.buildConfig = " + json.dumps(config) + ";")

    def build(self):
        return PACK["build"](self.out, self.root)

    def test_literal_build_directory(self):
        self.out = self.root / "build[1]"
        self.assertTrue(self.build().is_file())

    def test_reject_private_import_before_copying_wheel(self):
        (self.app / "runtime.py").write_text("from hug import _native")
        with self.assertRaisesRegex(SystemExit, "runtime.py:1"):
            self.build()
        self.assertFalse(list(self.out.glob("*.whl")))

    def test_deterministic_offline_pair_omits_scratch_files_and_preserves_runner(self):
        (self.web / "notes.txt").write_bytes(b"private")
        wheel = self.build()
        again = PACK["build"](self.root / "repeat", self.root)
        self.assertEqual(wheel.read_bytes(), again.read_bytes())
        with self.assertRaises(FileExistsError):
            self.build()
        with ZipFile(wheel) as archive:
            self.assertNotIn("hug_flutter/build/web/notes.txt", archive.namelist())
            self.assertEqual(
                archive.read("hug_flutter/__init__.py"),
                b'PROTOCOL_TAG = "3.0.0-alpha.3+protocol.28"\nREVIEWED_NUMERIC_FOCUS = True\nCOMPONENT_VERSION = 2\n',
            )
            metadata = archive.read(PACK["INFO"] + "/METADATA")
            self.assertIn(b"Requires-Dist: hug-dev==3.0.0a3\n", metadata)
            self.assertEqual(metadata.count(b"Requires-Dist:"), 1)
            self.assertEqual(
                [
                    i.filename
                    for i in archive.infolist()
                    if (i.external_attr >> 16) & 0o111
                ],
                ["hug_flutter/" + PACK["RUNNER"]],
            )

    def test_incomplete_or_linked_assets_are_refused(self):
        path = self.web / "assets/NOTICES"
        path.unlink()
        with self.assertRaisesRegex(ValueError, "NOTICES"):
            self.build()
        path.symlink_to(self.root / "LICENSE")
        with self.assertRaisesRegex(ValueError, "without links"):
            self.build()

    def test_wrong_architecture_or_non_executable(self):
        self.runner.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "not executable"):
            self.build()
        self.runner.chmod(0o755)
        (self.app / PACK["NATIVE"][1]).write_bytes(elf(183))
        with self.assertRaisesRegex(ValueError, "Architecture"):
            self.build()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_refuse_remote_renderer_and_mismatched_client(self):
        self.bootstrap.write_text(self.bootstrap.read_text().replace("true", "false"))
        with self.assertRaisesRegex(ValueError, "local CanvasKit"):
            self.build()
        (self.web / "version.json").write_text('{"package_name":"other"}')
        with self.assertRaisesRegex(ValueError, "Wrong application"):
            self.build()

    def test_refuse_extra_members_changed_runner_and_stale_checkout(self):
        wheel = self.build()
        (self.app / "runtime.py").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "differs from build input"):
            PACK["verify"](wheel, self.root)
        (self.app / "runtime.py").write_bytes(b"fixture")
        altered = self.root / wheel.name
        with ZipFile(wheel) as archive, ZipFile(altered, "w") as copy:
            for entry in archive.infolist():
                data = archive.read(entry)
                if entry.filename == "hug_flutter/" + PACK["RUNNER"]:
                    entry.external_attr = 0o100644 << 16
                copy.writestr(entry, data)
        with self.assertRaisesRegex(ValueError, "permissions"):
            PACK["verify"](altered, self.root)
        with ZipFile(wheel, "a") as archive:
            archive.writestr("hug_flutter/surprise.py", b"pass")
        with self.assertRaisesRegex(ValueError, "contents"):
            PACK["verify"](wheel, self.root)
