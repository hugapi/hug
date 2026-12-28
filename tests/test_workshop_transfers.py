"""Transfer fictional apps, run their reviewed recipes and protect earlier exports."""

import csv
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "examples"
HUG = Path(sys.executable).with_name("hug")


@unittest.skipUnless(sys.platform == "linux", "Linux source bundle")
class References(unittest.TestCase):
    def transfer(self, folder, target, *options):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = ROOT / folder / target
        subprocess.run(
            [HUG, "build", source, "--output", "app.hug", *options],
            cwd=root,
            check=True,
        )
        subprocess.run([HUG, "install", "app.hug", "--to", "app"], cwd=root, check=True)
        self.app = root / "app"
        self.launch("test", "--example", "Negative")

    def launch(self, *args, success=True):
        result = subprocess.run(
            [self.app / "launch", *args],
            cwd=self.app.parent,
            check=False,
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode == 0, success, result)
        return result.stdout + result.stderr

    def replay(self, result, checks):
        code = result.split("\nPython\n", 1)[1]
        (self.app / "replay.py").write_text(code + "\n" + checks)
        subprocess.run(
            [sys.executable, "-B", "replay.py"], cwd=self.app, check=True, timeout=15
        )

    def test_market(self):
        self.transfer("data_explorer", "explorer.py:report", "--include", "sales.csv")
        options = ("run", "--minimum", "6", "--columns", "Revenue")
        path = self.app / "selection.csv"
        self.assertIn("$388", self.launch(*options))
        self.assertFalse(path.exists())
        result = self.launch(*options, "--export")
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([row["sales"] for row in rows], ["154", "138", "96"])
        self.assertEqual(list(rows[0]), ["studio", "item", "sales"])
        self.replay(result, "assert sales == 388 and len(rows) == 3")
        self.assertIn(
            "Move selection.csv", self.launch("run", "--export", success=False)
        )
        self.assertIn(
            "Lower the minimum", self.launch("run", "--minimum", "99", success=False)
        )
        source = self.app / "sales.csv"
        with source.open("a") as stream:
            stream.write("Cedar,Cup,10,7\n")
        self.assertIn("$458", self.launch(*options))
        source.unlink()
        self.assertIn("Restore sales.csv", self.launch(*options, success=False))

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_landscape(self):
        self.transfer("image_workshop", "workshop.py:compare")
        options = ("run", "--width", "128", "--frame", "Banner", "--mode", "RGB")
        path = self.app / "landscape.png"
        self.assertIn("128 × 64 · RGB", self.launch(*options))
        self.assertFalse(path.exists())
        result = self.launch(*options, "--export")
        self.assertNotIn("image.show()", result)
        self.replay(
            result,
            """
from PIL import Image
with Image.open("landscape.png") as saved:
    assert saved.size == (128, 64) and saved.mode == "RGB"
    assert saved.tobytes() == image.tobytes()
""",
        )
        before = path.read_bytes()
        self.assertIn(
            "Move landscape.png", self.launch("run", "--export", success=False)
        )
        self.assertEqual(path.read_bytes(), before)
        self.assertIn("96 × 96 · L", self.launch("run"))
        portrait = self.launch("run", "--frame", "Portrait", "--mode", "1")
        self.assertIn("96 × 128 · 1", portrait)
        self.replay(
            portrait,
            """from workshop import landscape
assert image.tobytes() == landscape().crop((48, 0, 144, 128)).convert("1").tobytes()
""",
        )
        self.assertEqual(path.read_bytes(), before)
