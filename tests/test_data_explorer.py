"""Exercise user-selected CSV columns in a disposable copy of the explorer."""

import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._table_proof import capture_table

from hug import InputError

SOURCE = Path(__file__).resolve().parents[1] / "examples/data_explorer"
LEDGER = (
    b'studio,item,units,price\nElm,"Mug, blue",8,12\nMaple,Mug,11,14\n'
    b"Sage,Plate,10,24\nFir,Mug,2,35\n"
)


class ChosenLedger(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = shutil.copy(SOURCE / "explorer.py", self.root)
        self.load = runpy.run_path(str(app))["open_csv"]
        self.output = self.root / "selection.csv"

    def test_typed_selection_export_and_replay(self):
        options = {
            "columns": "Sales, item, units",
            "minimum": 6,
            "item": "mug",
            "reverse": True,
            "adjustment": -2,
        }
        with capture_table() as table:
            report = self.load(LEDGER, **options)
        self.assertFalse(self.output.exists())
        self.assertEqual(table["columns"], ["sales", "item", "units"])
        self.assertEqual(
            table["rows"], [["80", "Mug, blue", "8"], ["132", "Mug", "11"]]
        )
        self.assertIn("sales (int) · item (str) · units (int)", table["caption"])
        self.assertIn("19 units · $106.00 average per line", report)
        self.assertNotIn("Maple", report)
        self.load(LEDGER, export=True, **options)
        saved = self.output.read_text()
        self.assertEqual(saved, 'sales,item,units\n80,"Mug, blue",8\n132,Mug,11\n')
        with self.assertRaisesRegex(InputError, "Move selection.csv"):
            self.load(LEDGER, export=True)
        self.assertEqual(self.output.read_text(), saved)

        (self.root / "chosen.csv").write_bytes(LEDGER)
        (self.root / "replay.py").write_text(report.split("\nPython\n")[1])
        self.output.unlink()
        replay = subprocess.check_output(
            [sys.executable, "-B", "replay.py", "chosen.csv"],
            cwd=self.root,
            text=True,
            timeout=10,
        )
        self.assertEqual(
            replay.strip(),
            "[{'sales': 80, 'item': 'Mug, blue', 'units': 8}, "
            "{'sales': 132, 'item': 'Mug', 'units': 11}] 212",
        )
        self.assertFalse(self.output.exists())

    def test_correct_columns_before_export(self):
        for columns in ("item,private", "sales,", "ITEM, item", ""):
            with self.subTest(columns=columns), self.assertRaises(InputError) as error:
                self.load(LEDGER, columns=columns, export=True)
            self.assertEqual(error.exception.field, "columns")
            self.assertNotIn("private", error.exception.message)
            self.assertFalse(self.output.exists())
        self.load(LEDGER, columns="sales", export=True)
        self.assertEqual(self.output.read_text(), "sales\n240\n154\n96\n70\n")

    def test_correct_file_even_when_invalid_row_would_be_filtered_out(self):
        for record, hint in (
            (b"Private,Plate,2,12.50", "price"),
            (b"Private,Plate,-2,10", "units"),
            (b"Private, ,2,10", "item"),
            (b"Private,Large,Plate,2,10", "commas"),
            (b'Private,"Plate,2,10', "quoting"),
        ):
            with (
                self.subTest(record=record),
                capture_table() as preview,
                self.assertRaises(InputError) as error,
            ):
                self.load(LEDGER + record, item="mug", export=True)
            self.assertEqual(error.exception.field, "data")
            self.assertIn("line 6", error.exception.message)
            self.assertIn(hint, error.exception.message)
            self.assertNotIn("Private", error.exception.message)
            self.assertFalse(preview)
            self.assertFalse(self.output.exists())

    def test_largest_whole_dollar_sale_retains_its_last_digit(self):
        data = b"studio,item,units,price\nElm,Bowl,999999999,999999999\n"
        self.assertIn("$999999998000000001.00 average per line", self.load(data))
