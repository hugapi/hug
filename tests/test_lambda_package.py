"""Verify the installed Lambda packager without AWS, containers or credentials."""

import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from hug import _lambda_package as package

SOURCE = """from pathlib import Path
Path(__file__).with_name("imported").touch()
from words import prefix


def greeting(name: str):
    return prefix() + name
"""


class LambdaPackageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE)
        (self.root / "words.py").write_text('def prefix(): return "Hello "\n')

    def wheel(self, path="gadget.py", tag="py3-none-any"):
        wheel = self.root / "dependency.whl"
        with ZipFile(wheel, "w") as writer:
            writer.writestr(
                "dependency-1.dist-info/WHEEL", f"Wheel-Version: 1.0\nTag: {tag}\n"
            )
            writer.writestr(path, "def value(): return 42\n")
        return wheel

    def test_archive_is_explicit_static_and_reproducible(self):
        for file in (
            ".env",
            "credentials",
            "work.sqlite3",
            "private.py",
            "session.json",
            "cache.pyc",
        ):
            (self.root / file).write_bytes(b"fictional development value")
        wheel = self.wheel()
        # Archive rules are independent of the test machine's platform.
        with patch.object(
            package,
            "_runtime",
            return_value=[
                (package._NATIVE, b"fixture"),
                ("_hug_dev/_execution.py", b""),
            ],
        ):

            def build():
                return package.build(
                    self.source, "greeting", modules=["words.py"], wheels=[wheel]
                )

            with self.assertRaisesRegex(ValueError, "imports words"):
                package.build(self.source, "greeting")
            data = build()
            self.assertEqual(data, build())
            self.assertFalse((self.root / "imported").exists())
            report = package.inspect(data)
            self.assertEqual(report["runtime"], "python3.12")
            self.assertEqual(report["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(report["size"], len(data))
            self.assertEqual(report["handler"], "hug_lambda.handler")
            self.assertEqual(report["operation"], "greeting")
            self.assertEqual(report["source"], "_app/file.py")
            self.assertCountEqual(
                report["files"],
                [
                    "_app/file.py",
                    "_app/words.py",
                    "hug_lambda.py",
                    "hug-operation.json",
                    package._NATIVE,
                    "_hug_dev/_execution.py",
                    "gadget.py",
                    "dependency-1.dist-info/WHEEL",
                ],
            )
            with ZipFile(io.BytesIO(data)) as archive:
                for entry in archive.infolist():
                    self.assertEqual(stat.S_IMODE(entry.external_attr >> 16), 0o644)
                    content = archive.read(entry)
                    self.assertNotIn(b"fictional development value", content)
                    self.assertNotIn(os.fsencode(self.root), content)
            (self.root / "words.py").write_text(
                "raise AssertionError('must not import')\n"
            )
            self.assertNotEqual(data, build())
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                package.build(self.source, "greeting", modules=["file.py"])

    def test_literal_credentials_withhold_plan_without_echo(self):
        for source in (
            "password = 'fictional_marker'",
            "client(api_key='fictional_marker')",
        ):
            with self.assertRaisesRegex(ValueError, "literal credentials") as raised:
                package._check_imports({"_app/file.py": source.encode()})
            self.assertNotIn("fictional_marker", str(raised.exception))

    def test_module_selection_rejects_traversal_and_secret_files(self):
        for path in [
            "../outside.py",
            ".env",
            "foo.bar.py",
            "credentials.py",
            "app/.venv/python.py",
            "foo.db",
            "data.json",
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                package._module(self.root, Path(path))
        if os.name == "posix":
            (self.root / "linked.py").symlink_to(self.source)
            (self.root / "other").symlink_to(self.root, target_is_directory=True)
            for path in ["linked.py", "other/file.py"]:
                with self.assertRaises(ValueError):
                    package._module(self.root, Path(path))

    def test_unsupported_wheels_and_unsafe_archive_members(self):
        for name in (
            "../x",
            "/x",
            "a//b",
            "danger.pth",
            ".aws/credentials",
            "hug/__init__.py",
            "json.py",
            "s.key",
            "logs.sqlite",
            "mod.so",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                list(package._dependency(self.wheel(name)))
        for tag in (
            "cp311-cp311-manylinux_2_17_x86_64",
            "cp312-cp312-win_amd64",
            "cp312-cp312-manylinux_2_17_aarch64",
        ):
            with (
                self.subTest(tag=tag),
                self.assertRaisesRegex(ValueError, "Python 3.12"),
            ):
                list(package._dependency(self.wheel(tag=tag)))
        link = ZipInfo("link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(ValueError):
            list(package._dependency(self.wheel(link)))
        with (
            patch.object(package, "_MAX_UNPACKED", 10),
            self.assertRaisesRegex(ValueError, "250 MiB"),
        ):
            list(package._dependency(self.wheel()))
        with self.assertRaises(ValueError):
            package.inspect(b"broken")
        with self.assertRaises(ValueError):
            package.inspect(self.wheel().read_bytes())

    def test_native_requirements(self):
        data = b"\x7fELF\x02\x01" + bytes(10) + b"\x03\0>\0GLIBC_2.34\0"
        package._native_check("example", data)
        with self.assertRaisesRegex(ValueError, "glibc"):
            package._native_check("example", data + b"GLIBC_2.39\0")
        with self.assertRaisesRegex(ValueError, "x86-64"):
            package._native_check("example", b"wrong architecture")

    @unittest.skipUnless(sys.platform == "linux", "managed Linux extension")
    def test_installed_zip_in_a_clean_interpreter(self):
        try:
            data = package.build(self.source, "greeting", modules=["words.py"])
        except ValueError as error:
            if any(
                marker in str(error)
                for marker in ("newer glibc", "x86-64 Linux", "Hug Linux x86_64")
            ):
                self.skipTest(str(error))
            raise
        unpacked = self.root / "task"
        with ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(unpacked)
        probe = """import json,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from hug_lambda import handler
reply=handler(dict(action="describe",name="greeting"),None)
assert not Path("_app/imported").exists()
result=handler(dict(action="invoke",name="greeting",id=reply["id"],values={"name":"Ada"}),None)
assert Path("_app/imported").exists()
print(json.dumps(result))
"""
        out = subprocess.run(
            [sys.executable, "-IBS", "-c", probe],
            cwd=unpacked,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["value"], "Hello Ada")
