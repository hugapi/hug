"""Exercise the isolated bundle module with a disposable sender and recipient."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_failed_flutter_create_reports_cli_error(self):
        flutter = self.sender / "flutter"
        flutter.write_text("#!/bin/sh\nexit 7\n")
        flutter.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.sender)):
            self.command(
                "build",
                ".",
                "--export-flutter",
                "--output",
                "host",
                error="exit status 7",
            )
        self.assertFalse((self.sender / "host").exists())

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

    def test_launcher_keeps_the_selected_target_across_local_clients(self):
        from hug._bundle import _launcher

        executable = self.root / "runtime" / "python"
        executable.parent.mkdir()
        client = executable.with_name("hug")
        client.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        client.chmod(0o700)
        launcher = self.receiver / "launch"
        launcher.write_text(_launcher("sales file.py:quote", executable))
        for mode, args in (
            ("web", ["web", "--html", "--no-open", "sales file.py:quote"]),
            ("flutter-web", ["web", "--no-open", "sales file.py:quote"]),
            ("tui", ["tui", "sales file.py:quote"]),
            ("ui", ["ui", "sales file.py:quote"]),
        ):
            options = ["--no-open"] if "web" in mode else []
            actual = subprocess.check_output(
                ["sh", launcher, mode, *options], text=True, timeout=5
            )
            self.assertEqual(actual.splitlines(), args)

    def test_selected_public_examples_replay_after_transfer(self):
        case = {
            "id": "Greeting",
            "name": "Greeting",
            "inputs": {"name": "Ada"},
            "expectation": {"kind": "returns", "value": "Welcome Ada"},
        }
        companion = self.sender / "file.greet.examples.json"
        companion.write_text(json.dumps({"version": 1, "cases": [case]}))
        (self.sender / "file.other.examples.json").write_text("{}")
        self.command("build", "greet")
        self.command("install", self.sender / "greet.hug")
        app = self.receiver / "greet"
        self.assertEqual((app / companion.name).read_bytes(), companion.read_bytes())
        self.assertFalse((app / "file.other.examples.json").exists())
        self.assertFalse((app / "imported").exists())
        result = subprocess.check_output(
            [
                Path(sys.executable).with_name("hug"),
                "test",
                "greet",
                "--example",
                "Greeting",
            ],
            cwd=app,
            timeout=15,
            text=True,
        )
        self.assertIn("PASS", result)

    def test_launcher_replays_adjacent_choices_only_on_explicit_request(self):
        self.file.write_text(self.file.read_text().replace("name: str", "name"))
        self.file.with_suffix(".pyi").write_text(
            'from typing import Literal\ndef greet(name: Literal["Ada", "Kim"]) -> str: ...\n'
        )
        (self.sender / "file.greet.examples.json").write_text(
            '{"version":1,"cases":[{"id":"Greeting","inputs":{"name":"Ada"},'
            '"expectation":{"kind":"returns","value":"Welcome Ada"}}]}'
        )
        self.command("build", "greet")
        self.command("install", self.sender / "greet.hug")
        app = self.receiver / "greet"
        denied = subprocess.run(
            [app / "launch", "test"],
            cwd=self.root,
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(denied.returncode, 2)
        self.assertIn(b"--example", denied.stderr)
        self.assertFalse((app / "imported").exists())
        result = subprocess.check_output(
            [app / "launch", "test", "--example", "Greeting"],
            cwd=self.root,
            timeout=15,
            text=True,
        )
        self.assertIn("PASS", result)

    def test_transferred_stub_preserves_choices_and_sibling_declarations(self):
        (self.sender / "ship.py").write_text("def mode(kind='fast'): return kind\n")
        (self.sender / "ship.pyi").write_text(
            "from typing import Literal\n"
            'def mode(kind: Literal["fast", "slow"] = ...) -> str: ...\n'
        )
        (self.sender / "file.pyi").write_text("def greet(name: str) -> str: ...\n")
        (self.sender / "extra.pyi").write_text("Size = int\n")
        self.command("build", "mode", "--include", "file.py", "--include", "extra.pyi")
        bundle = shutil.move(self.sender / "mode.hug", self.receiver / "mode.hug")
        shutil.rmtree(self.sender)
        self.command("install", bundle)
        app = self.receiver / "mode"
        self.assertEqual(
            {p.name for p in app.glob("*.pyi")}, {"ship.pyi", "file.pyi", "extra.pyi"}
        )
        launch = [app / "launch", "run", "--kind"]
        self.assertEqual(
            subprocess.check_output(
                launch + ["slow"], cwd=self.root, text=True, timeout=10
            ).strip(),
            "slow",
        )
        rejected = subprocess.run(
            launch + ["bogus"],
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertIn("invalid_choice", rejected.stderr)

    def test_external_stub_precedence_and_symlink_refusal(self):
        stub = self.sender / "file.pyi"
        stub.write_text("def greet(name: str) -> str: ...\n")
        override = self.root / "overrides"
        override.mkdir()
        shutil.copy(stub, override)
        with patch.dict(os.environ, HUG_STUB_PATH=str(override)):
            self.command("build", "greet", error="HUG_STUB_PATH unset")
        package = self.sender / "file-stubs"
        package.mkdir()
        shutil.copy(stub, package / "__init__.pyi")
        (self.sender / "other.py").write_text("def other(): pass\n")
        self.command("build", "other.py", "--include", "file.py", error="stub-package")
        shutil.rmtree(package)
        stub.unlink()
        stub.symlink_to(override / "file.pyi")
        self.command("build", "greet", error="file.pyi")
        self.assertFalse(list(self.sender.glob("*.hug")))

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
