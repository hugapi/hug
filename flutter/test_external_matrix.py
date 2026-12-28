"""Driver checks without a display, installed libraries or live calls."""

import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_external_matrix import journey, result_metrics


class MatrixTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.ui = Mock()
        self.ui.warning.return_value = "account’s access\n\nOrigin  ·  source.py"
        self.ui.screenshot.side_effect = lambda path: path.write_bytes(b"\x89PNG")
        self.row = {
            "target": "idna.encode",
            "expected": "example.com",
            "inputs": {"s": "example.com"},
            "origin": "source.py",
            "edited": [],
            "reason": "",
            "screenshots": {},
        }

    def exercise(self):
        journey(self.ui, self.row, self.folder, time.monotonic())

    def test_cancels_then_confirms_once(self):
        self.ui.texts.side_effect = [[], ["Result\nb'example.com'"]]
        self.exercise()
        self.assertEqual(
            self.ui.tap.call_args_list,
            [call("Run"), call("Cancel"), call("Run"), call("Import and run")],
        )
        self.ui.enter.assert_called_once_with("s", "example.com")
        self.ui.verify.assert_called_once_with("s", "example.com")
        self.assertTrue(self.row["semantic_match"])
        self.assertFalse(self.row["result_match"])

    def test_origin_change_stops_before_import(self):
        warning = self.ui.warning.return_value
        self.ui.warning.side_effect = [warning, warning + ".other"]
        self.ui.texts.return_value = []
        with self.assertRaisesRegex(RuntimeError, "origin"):
            self.exercise()
        self.assertNotIn(call("Import and run"), self.ui.tap.call_args_list)

    def test_unavailable_has_no_input_or_submit(self):
        self.row["reason"] = "Read only"
        self.exercise()
        self.ui.enter.assert_not_called()
        self.ui.tap.assert_not_called()
        self.assertEqual(self.row["status"], "unavailable")

    def test_result_after_cancel_stops_journey(self):
        self.ui.texts.return_value = ["Result\nunexpected"]
        with self.assertRaisesRegex(RuntimeError, "after cancellation"):
            self.exercise()
        self.assertEqual(self.ui.tap.call_args_list, [call("Run"), call("Cancel")])

    def test_error_preserved_without_retry(self):
        self.ui.texts.side_effect = [[], ["Error: stopped"]]
        self.exercise()
        self.assertEqual(self.row["diagnostic"], "Error: stopped")
        self.assertNotIn("display", self.row)
        self.assertEqual(self.ui.tap.call_args_list.count(call("Import and run")), 1)

    def test_structured_and_truncated_displays(self):
        for header, match in (("Result", True), ("Result (truncated)", False)):
            metrics = result_metrics(
                "PIL.ImageColor.getrgb",
                header + "\n[\n  128,\n  64,\n  32\n]",
                "(128, 64, 32)",
            )
            self.assertEqual(metrics["semantic_match"], match)


if __name__ == "__main__":
    unittest.main()
