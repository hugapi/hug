"""Test the pair checker offline, without Qt, Studio or any active listener."""

import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
PAIR = runpy.run_path(str(ROOT / "tools/verify_pair.py"))


class PairedInstall(unittest.TestCase):
    def test_only_accept_local_wheel_inputs(self):
        with self.assertRaisesRegex(RuntimeError, "local hug wheel"):
            PAIR["verify"](Path("source.tar.gz"), Path("studio.whl"))

    def test_successful_process_exit_does_not_prove_web_readiness(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project = root / "app"
        project.mkdir()
        with self.assertRaisesRegex(RuntimeError, "did not start"):
            PAIR["launch"]([sys.executable, "-I", "-c", "pass"], project, os.environ)

    def test_require_an_inert_preview_for_the_selected_function(self):
        preview = PAIR["web_preview"]
        connect = Mock()
        self.enterContext(patch.dict(preview.__globals__, HTTPConnection=connect))
        for invalid in (
            "http://127.0.0.1:8000/",
            "https://example.org:8000/#sample",
            "http://example.org:8000/#sample",
        ):
            with self.assertRaisesRegex(RuntimeError, "loopback"):
                preview(invalid)
        connect.assert_not_called()
        response = connect.return_value.getresponse.return_value
        response.status = 200
        target = "http://127.0.0.1:8000/#sample"
        inputs = (
            '<input type="number" name="weight">'
            '<input type="checkbox" name="international">'
        )
        button = '<button type="button" disabled>Calculate</button>'
        valid = {"name": "calculate_shipping", "html": inputs + button}
        for change in (
            {"name": "another_function"},
            {"html": (inputs + button).replace('type="number"', 'type="text"')},
            {
                "html": (inputs + button).replace(
                    'type="number"', 'type="text" inputmode="numeric"'
                )
            },
            {"html": '<input name="weight">'},
            {"html": f"<FORM>{inputs}{button}</FORM>"},
            {"html": inputs},
            {"html": inputs + button.replace("disabled", "aria-disabled=true")},
            {"html": inputs + button.replace('type="button"', 'type="submit"')},
            {"html": inputs + button + "<button>Submit</button>"},
            {"html": f"<!-- {inputs} -->{button}"},
        ):
            response.read.return_value = json.dumps(valid | change)
            with self.assertRaisesRegex(RuntimeError, "inert"):
                preview(target)
        for numeric in ('type="number"', 'type="text" inputmode="decimal"'):
            response.read.return_value = json.dumps(
                valid | {"html": (inputs + button).replace('type="number"', numeric)}
            )
            preview(target)

    def test_kit_contains_only_the_verified_pair_and_disposable_sources(self):
        from hashlib import sha256
        from zipfile import ZipFile

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        core = root / "hug_dev-3-cp311-abi3-linux_x86_64.whl"
        studio = root / "hug_studio-1-py3-none-linux_x86_64.whl"
        pure = [
            root / f"{name}-3-py3-none-any.whl"
            for name in ("hug", "hug_cli", "hug_storage", "hug_tui")
        ]
        for wheel in (core, *pure, studio):
            wheel.write_bytes(wheel.name.encode())
        report = {
            "protocol": "3.0.0-alpha.2+protocol.27",
            "web": "ready",
            "native": "not requested",
            "wheels": {
                path.name: sha256(path.read_bytes()).hexdigest()
                for path in (core, *pure, studio)
            },
        }
        build = PAIR["owner_kit"]
        output = root / "demo.zip"
        with self.assertRaisesRegex(RuntimeError, "both"):
            build(output, core, studio, report)
        report["native"] = "ready"
        first = build(output, core, studio, report)
        self.assertEqual(first, build(root / "other.zip", core, studio, report))
        with self.assertRaises(FileExistsError):
            build(output, core, studio, report)
        with ZipFile(output) as archive:
            self.assertEqual(
                set(archive.namelist()),
                {
                    "README.md",
                    "blank/",
                    "SHA256SUMS",
                    "shipping/file.py",
                    "shipping/file.calculate_shipping.hug.json",
                    "board/board.py",
                    "library/books.py",
                    "wheelhouse/" + core.name,
                    *(f"wheelhouse/{wheel.name}" for wheel in pure),
                    "wheelhouse/" + studio.name,
                },
            )
            guide = archive.read("README.md")
            self.assertIn(report["protocol"].encode(), guide)
            self.assertIn(b"hug web calculate_shipping", guide)
            self.assertIn(b"hug web board.py", guide)
            self.assertIn(b"hug design calculate_shipping", guide)
            self.assertIn(b"hug test calculate_shipping --interfaces", guide)
            fixture = "shipping/file.calculate_shipping.hug.json"
            self.assertEqual(
                archive.read(fixture), (ROOT / "examples" / fixture).read_bytes()
            )
            self.assertIn(b"python3.12 -m venv .venv", guide)
            self.assertLess(
                guide.index(b"unset HUG_PYTHON"), guide.index(b"hug --protocol")
            )
            for line in archive.read("SHA256SUMS").decode().splitlines():
                digest, name = line.split("  ")
                self.assertEqual(digest, sha256(archive.read(name)).hexdigest())
        latest = root / "latest.zip"
        tag = "3.0.0-alpha.3+protocol.28"
        build(latest, core, studio, report | {"protocol": tag})
        with ZipFile(latest) as archive:
            guide = archive.read("README.md")
            self.assertIn(tag.encode(), guide)
            self.assertIn(b"hug[studio]==3.0.0a3", guide)
            self.assertNotIn(b"protocol.27", guide)
            self.assertIn(b"quotes/README.md", guide)
            for name in ("README.md", "file.py", "file.quote_shipping.hug.json"):
                self.assertEqual(
                    archive.read("quotes/" + name),
                    (ROOT / "examples/quotes" / name).read_bytes(),
                )
        previous = root / "previous.zip"
        build(
            previous, core, studio, report | {"protocol": "3.0.0-alpha.2+protocol.26"}
        )
        with ZipFile(previous) as archive:
            guide = archive.read("README.md")
            self.assertIn(b"3.0.0-alpha.2+protocol.26", guide)
            self.assertIn(b"hug ui --web calculate_shipping", guide)
            self.assertNotIn(b"protocol.27", guide)
        with self.assertRaisesRegex(RuntimeError, "protocol"):
            build(root / "unknown.zip", core, studio, report | {"protocol": "unknown"})
        core.write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "changed"):
            build(root / "changed.zip", core, studio, report)
        self.assertFalse((root / "changed.zip").exists())
