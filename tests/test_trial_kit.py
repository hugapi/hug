"""Keep participants' initial projects blank and their wheel installation offline."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "research/usability/prepare.py"


class TrialKit(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.root / "trial kit.zip"

    def build(self, wheel, *, success=True):
        proc = subprocess.run(
            [sys.executable, "-IB", SCRIPT, wheel, self.output],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(proc.returncode, 0 if success else 2, proc.stderr)
        return proc.stdout

    def test_no_output_for_unusable_wheel(self):
        wheel = self.root / "hug-3.0.0a2-cp311-abi3-linux_x86_64.whl"
        wheel.write_bytes(b"not a wheel")
        self.build(wheel, success=False)
        self.assertFalse(self.output.exists())

    @unittest.skipUnless(os.getenv("HUG_TRIAL_WHEEL"), "requires a trusted local wheel")
    def test_reproducible_kit_without_solutions(self):
        wheel = Path(os.environ["HUG_TRIAL_WHEEL"]).resolve()
        manifest = json.loads(self.build(wheel))
        before = self.output.read_bytes()
        self.build(wheel, success=False)
        self.assertEqual(self.output.read_bytes(), before)
        self.output = self.root / "second.zip"
        self.build(wheel)
        self.assertEqual(self.output.read_bytes(), before)
        with ZipFile(self.output) as archive:
            self.assertEqual(
                archive.namelist(),
                ["project/", "quickstart.md", "wheelhouse/" + wheel.name],
            )
            self.assertEqual(archive.read("project/"), b"")
            project = archive.getinfo("project/")
            self.assertEqual(project.create_system, 3)
            self.assertEqual(project.external_attr >> 16, 0o40700)
            self.assertTrue(project.external_attr & 0x10)
            self.assertEqual(
                archive.read("wheelhouse/" + wheel.name), wheel.read_bytes()
            )
            sheet = archive.read("quickstart.md")
            self.assertEqual(
                hashlib.sha256(sheet).hexdigest(), manifest["quickstart_sha256"]
            )
            self.assertEqual(
                hashlib.sha256(wheel.read_bytes()).hexdigest(), manifest["wheel_sha256"]
            )
            self.assertIn(b"--no-index --find-links ../wheelhouse", sheet)
            self.assertNotIn(b"calculate_shipping", sheet)
            self.assertNotIn(os.fsencode(self.root), sheet)

    @unittest.skipUnless(os.getenv("HUG_TRIAL_WHEEL"), "requires a trusted local wheel")
    def test_solo_kit(self):
        wheel = Path(os.environ["HUG_TRIAL_WHEEL"]).resolve()
        subprocess.run(
            [sys.executable, "-IB", SCRIPT.with_name("solo.py"), wheel, self.output],
            cwd=self.root,
            check=True,
            timeout=25,
        )
        with ZipFile(self.output) as archive:
            self.assertEqual(
                set(archive.namelist()),
                {
                    "project/",
                    "quickstart.md",
                    "wheelhouse/" + wheel.name,
                    "README.md",
                    "A.md",
                    "B.md",
                    "C.md",
                    "D.md",
                    "F.md",
                },
            )
            self.assertIn(
                hashlib.sha256(wheel.read_bytes()).hexdigest(),
                archive.read("README.md").decode(),
            )
            self.assertIn(b"calculate_shipping", archive.read("A.md"))
            self.assertIn(b"desktop or browser form", archive.read("A.md"))
            start = archive.read("README.md")
            self.assertIn(b"unset HUG_PYTHON", start)
            self.assertIn(b"hug ui board.py", start)
            self.assertIn(b"hug web --html board.py", start)
            guide = archive.read("quickstart.md")
            for step in (
                b"hug[app]",
                b"hug-flutter",
                b"hug ui minutes",
                b"hug web --html minutes",
                b"hug ui app.py",
                b"hug web --html app.py",
            ):
                self.assertIn(step, guide)
            change = archive.read("B.md").decode()
            self.assertIn("leave the weight blank", change)
            self.assertIn("Check what the form kept", change)
            self.assertNotIn("unsupported", change)
            self.assertNotIn("browser", change)
            command = " ".join(archive.read("C.md").decode().split())
            self.assertIn("command line", command)
            self.assertIn("unsupported speed", command)
            self.assertIn("without a quote", command)
            self.assertIn("international express delivery for weight 10", command)
            self.assertIn("working link", command)
            self.assertEqual(
                archive.read("quickstart.md"),
                SCRIPT.with_name("quickstart.md").read_bytes(),
            )
            archived = (
                SCRIPT.with_name("cards.md")
                .read_text(encoding="utf-8")
                .split("\n---\n")
            )
            self.assertIn("unsupported speed", archived[2])
            for letter, index in (("D", 4), ("F", 6)):
                self.assertEqual(
                    archive.read(letter + ".md").decode(),
                    archived[index].strip() + "\n",
                )
            for card in ("A.md", "B.md", "C.md", "D.md", "F.md"):
                self.assertNotIn(b"assigned", archive.read(card))
