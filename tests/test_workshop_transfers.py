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

    def test_market_scenario_and_recovery(self):
        self.transfer("data_explorer", "explorer.py:report", "--include", "sales.csv")
        self.launch("test", "--example", "Market")
        source = self.app / "sales.csv"
        original = source.read_bytes()
        path = self.app / "selection.csv"
        for args, message in (
            (("--minimum", "1.5"), "minimum"),
            (("--columns", "Hidden"), "columns"),
            (("--item", "Teapot"), "Clear the item"),
            (("--adjustment", "-13"), "Reduce the discount"),
        ):
            with self.subTest(args=args):
                self.assertIn(
                    message, self.launch("run", *args, "--export", success=False)
                )
                self.assertFalse(path.exists())

        options = ("run", "--item", "mUg", "--reverse", "--columns", "Revenue")
        result = self.launch(*options, "--adjustment", "-2")
        self.assertIn("19 units · $106.00 average per line", result)
        self.replay(
            result, "assert sales == 212 and [r['sales'] for r in rows] == [80, 132]"
        )
        self.assertFalse(path.exists())
        self.launch(*options, "--adjustment", "-2", "--export")
        saved = path.read_bytes()
        self.assertEqual(
            saved.splitlines(),
            [b"studio,item,sales", b"Linden,Mug,80", b"Cedar,Mug,132"],
        )
        self.assertIn(
            "Move selection.csv", self.launch(*options, "--export", success=False)
        )
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(source.read_bytes(), original)
        self.assertIn("$250 sales", self.launch(*options))
        result = self.launch(
            "run", "--studio", "Cedar", "--order", "price", "--columns", "Prices"
        )
        self.replay(
            result, "assert [r['price'] for r in rows] == [21, 14] and sales == 196"
        )

    def test_market_chosen_csv_and_preview_preserve_return_value(self):
        from hug._table_proof import capture_table

        from hug import InputError

        self.transfer("data_explorer", "explorer.py:report", "--include", "sales.csv")
        spec = importlib.util.spec_from_file_location(
            "explorer", self.app / "explorer.py"
        )
        market = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(market)
        expected = market.report(minimum=6, columns="Revenue")
        with capture_table() as preview:
            self.assertEqual(market.report(minimum=6, columns="Revenue"), expected)
        self.assertEqual(preview["columns"], ["studio", "item", "sales"])
        self.assertEqual(preview["rows"][0], ["Cedar", "Mug", "154"])
        self.assertIn("$388", preview["caption"])

        (self.app / "sales.csv").unlink()
        for data in (b"", b"\xff", b"studio,item,units,price\nA,B,no,3"):
            with self.assertRaises(InputError) as error:
                market.open_csv(data, export=True)
            self.assertEqual(error.exception.field, "data")
        chosen = self.app / "chosen.csv"
        chosen.write_bytes(
            b'studio,item,units,price\nAsh,"Blue, bowl",7,18\nFir,Mug,3,12\n'
        )
        result = market.open_csv(
            chosen.read_bytes(), studio="Ash", columns="Prices", adjustment=-1
        )
        self.assertIn("$119 sales", result)
        script = self.app / "replay.py"
        script.write_text(
            result.split("\nPython\n")[1]
            + "\nassert sales == 119 and rows == [{'studio': 'Ash', 'item': 'Blue, bowl', 'price': 17}]"
        )
        subprocess.run(
            [sys.executable, "-B", script, chosen], cwd=self.app, check=True, timeout=15
        )
        self.assertFalse((self.app / "selection.csv").exists())
        self.assertEqual(
            market.selection(["Ash,Cup,7,18"], columns="Stock"),
            {
                "rows": [{"item": "Cup", "units": 7}],
                "summary": {"units": 7, "sales": 126},
            },
        )

    def test_market_rejects_bad_ledger_before_export_and_bounds_preview(self):
        self.transfer("data_explorer", "explorer.py:report", "--include", "sales.csv")
        source = self.app / "sales.csv"
        path = self.app / "selection.csv"
        original = source.read_bytes()
        for broken in (
            b"studio,item,units,units\n",
            original + b"Cedar,Cup,-1,5\n",
            original + b"Cedar,Cup,2,5,extra\n",
            original + b"Cedar,Cup,1\n",
            original + b'Cedar,"Cup,1,5\n',
            original + b"\xff",
        ):
            source.write_bytes(broken)
            self.assertIn("sales.csv", self.launch("run", "--export", success=False))
            self.assertFalse(path.exists())
        source.write_bytes(original + b'Cedar,"Cup, blue",10,7\n' * 16)
        result = self.launch("run", "--export")
        self.assertIn("First 20 shown", result)
        self.assertIn("22 lines · $1719 sales", result)
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 22)
        self.assertEqual(sum(row["item"] == "Cup, blue" for row in rows), 16)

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
