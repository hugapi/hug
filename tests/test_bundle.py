"""Exercise the isolated bundle module with a disposable sender and recipient."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import FIXTURE


@unittest.skipUnless(sys.platform == "linux", "Linux launcher")
class Bundle(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug transfer "))
        )
        self.sender = self.root / "sender"
        self.sender.mkdir()
        self.receiver = self.root / "receiver"
        self.receiver.mkdir()
        self.file = self.sender / "file.py"
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def greet(name: str):\n    return "Welcome " + name\n'
        )

    def command(self, *args, error=None):
        result = subprocess.run(
            [sys.executable, "-IB", "-m", "hug._bundle", *args],
            check=False,
            cwd=self.sender if args[0] == "build" else self.receiver,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def test_only_launch_imports_from_an_explicit_file_set(self):
        for name in (
            "private.py",
            "workshop.sqlite3",
            ".env",
            "README.md",
            "requirements.txt",
            "file.hug.toml",
        ):
            (self.sender / name).write_text("")
        self.command(
            "build",
            "greet",
            "--include",
            "README.md",
            "--include",
            "requirements.txt",
            "--capability",
            "Write a marker",
        )
        bundle = shutil.move(self.sender / "greet.hug", self.receiver / "gift.hug")
        self.assertFalse((self.sender / "imported").exists())
        shutil.rmtree(self.sender)
        info = json.loads(self.command("install", bundle, "--inspect"))
        self.assertEqual(info["target"], "file.py:greet")
        self.assertEqual(info["capabilities"], ["Write a marker"])
        self.assertEqual(
            set(info["files"]),
            {"README.md", "requirements.txt", "file.hug.toml", "file.py"},
        )
        self.assertEqual(list(self.receiver.iterdir()), [bundle])
        destination = self.receiver / "Today’s gift"
        self.command("install", bundle, "--to", destination)
        marker = destination / "imported"
        self.assertFalse(marker.exists())
        for name in ("Ada", "Kim"):
            result = subprocess.check_output(
                [destination / "launch", "run", name],
                cwd=self.root,
                timeout=10,
                text=True,
            )
            self.assertEqual(result.strip(), f"Welcome {name}")
            self.assertTrue(marker.exists())
        self.command("install", bundle, "--to", destination, error="already exists")
        self.assertTrue(marker.exists())

    def test_fixtures_and_existing_output(self):
        shutil.copy(FIXTURE, self.file)
        cases = FIXTURE.with_name("file.calculate_shipping.hug.json")
        shutil.copy(cases, self.sender)
        self.command("build", "calculate_shipping")
        bundle = self.sender / "calculate_shipping.hug"
        original = bundle.read_bytes()
        self.command("build", "file.py", "--output", bundle, error="already exists")
        self.assertEqual(bundle.read_bytes(), original)
        self.command("install", bundle)
        self.assertEqual(
            (self.receiver / "calculate_shipping" / cases.name).read_bytes(),
            cases.read_bytes(),
        )

    def test_require_explicit_target_and_regular_siblings(self):
        shutil.copy(self.file, self.sender / "other.py")
        self.command("build", "greet", error="Found 2")
        self.command("build", "file.py:missing", error="No top-level function")
        self.command(
            "build", "file.py:greet", "--include", "../file.py", error="Unsupported"
        )
        (self.sender / "link.py").symlink_to(self.file)
        self.command("build", "link.py", error="link.py")
        self.file.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
        self.command("build", "file.py", error="2 MiB")
        self.assertFalse(list(self.sender.glob("*.hug")))

    def test_refuse_malformed_bundles_before_writing(self):
        bundle = self.sender / "greet.hug"
        self.command("build", "file.py:greet")
        valid = json.loads(bundle.read_text())
        for key in (
            "../other.py",
            "/outside.py",
            "launch",
            ".env",
            "folder/name.py",
            "a\0.py",
        ):
            with self.subTest(key=key):
                bundle.write_text(
                    json.dumps(valid | {"files": valid["files"] | {key: ""}})
                )
                self.command("install", bundle, error="Unsupported")
        for change in (
            {"target": "other.py"},
            {"target": "file.py:bad;command"},
            {"format": 2},
            {"capabilities": "no"},
            {"files": []},
            {"launch": "extra"},
        ):
            bundle.write_text(json.dumps(valid | change))
            self.command("install", bundle, error="hug-source-1")
        bundle.write_text('{"target": "a", "target": "b"}')
        self.command("install", bundle, error="Duplicate")
        self.assertEqual(list(self.receiver.iterdir()), [])
