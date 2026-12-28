"""Local object actions stay separate from one-shot calls and public APIs."""

import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock

from hug._explorer import Explorer
from hug._tui_explorer import Library
from hug._tui_objects import Objects


class TerminalObjects(unittest.TestCase):
    def setUp(self):
        self.screen = Mock(rows=[])
        self.screen.confirm_library.return_value = "once"
        self.screen.confirm.return_value = True

    def view(self, module, name):
        from hug._workspace import Workspace

        workspace = Workspace()
        self.addCleanup(workspace.close)
        view = Objects(workspace)
        view.module = module
        view.symbol = {"name": name, "signature": "()"}
        view.prepare()
        self.assertTrue(view.describe(self.screen, module=module, name=name))
        view.base = view.description
        return view

    def test_browse_only_and_one_shot_are_separate(self):
        view = Library(Explorer("os.system"))
        view.render(self.screen)
        self.assertFalse(
            any(call.args[0] == "w" for call in self.screen.shortcut.call_args_list)
        )
        self.assertIsNone(view.objects)
        view = Library(Explorer("datetime.date"))
        view.render(self.screen)
        self.assertTrue(
            any(call.args[0] == "w" for call in self.screen.shortcut.call_args_list)
        )
        self.assertIsNone(view.objects)

    def test_bad_json_and_denial_never_send(self):
        workspace = Mock()
        view = Objects(workspace)
        view.module = "datetime"
        view.symbol = {"name": "date"}
        view.base = {"revision": "reviewed"}
        view.prepare()
        for invalid in ["{}", "[1,", "[" * 2000]:
            self.screen.ask.return_value = invalid
            view.edit(self.screen, "args")
            self.assertEqual(view.args, [])
            self.assertIn("JSON array", self.screen.message)
        self.screen.confirm_library.return_value = None
        view.run(self.screen)
        workspace.request.assert_not_called()

    def test_history_excludes_inputs_and_suggestions_show_labels_only(self):
        s = self.screen
        view = self.view("collections", "Counter")
        view.args = [["private fruit"]]
        view.run(s)
        view.history(s)
        history = s.dialog.call_args.args[1]
        self.assertIn("collections.Counter", history[0])
        self.assertNotIn("private fruit", str(history))
        s.ask.return_value = "update"
        view.method_choice(s)
        token = view.result["token"]
        view.suggestions = [
            {"parameter": "items", "type": "Counter", "tokens": [token]}
        ]
        view.render(s)
        s.paragraph.assert_any_call("items · Counter · result_1")
        self.assertNotIn(token, str(s.mock_calls))
        self.assertEqual(len(view.objects), 1)

    def test_attribute_requires_separate_one_time_review(self):
        s = self.screen
        view = self.view("pathlib", "PurePath")
        view.args = ["fruit.csv"]
        view.run(s)
        s.ask.return_value = "_parts"
        view.read_attribute(s)
        s.confirm.assert_not_called()
        s.ask.return_value = "suffix"
        s.confirm.return_value = False
        view.read_attribute(s)
        self.assertEqual(len(view.objects), 1)
        s.confirm.return_value = True
        view.read_attribute(s)
        self.assertEqual(view.result["preview"]["text"], ".csv")
        self.assertFalse(view.grants)

    def test_date_method_failure_keeps_inputs_without_retry(self):
        s = self.screen
        view = self.view("datetime", "date")
        view.args = [2024, 2, 29]
        view.label = "original"
        view.run(s)
        self.assertIn("2024-02-29", view.result["preview"]["text"])
        s.ask.return_value = "replace"
        view.method_choice(s)
        view.kwargs = {"year": 2025}
        view.run(s)
        s.dialog.assert_called_once()
        self.assertEqual(len(view.objects), 1)
        self.assertEqual(view.method, "replace")
        self.assertEqual(view.kwargs, {"year": 2025})

    def test_prefix_requires_explicit_choice_for_both_preview_and_export(self):
        s = self.screen
        view = self.view("pathlib", "Path")
        view.args = ["sample"]
        view.run(s)
        s.ask.return_value = "relative_to"
        view.method_choice(s)
        view.args = ["other"]
        view.run(s)
        view.history(s)
        history = s.dialog.call_args.args[1]
        self.assertIn("Effects unknown", history[0])
        self.assertIn("failed (ValueError)", history[1])
        s.dialog.reset_mock()
        s.ask.reset_mock()
        s.confirm.return_value = False
        view.source(s)
        view.source(s, True)
        s.dialog.assert_not_called()
        s.ask.assert_not_called()
        s.confirm.return_value = True
        view.source(s)
        self.assertIn("relative_to raised ValueError", str(s.dialog.call_args.args[1]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "prefix.py")
            s.ask.return_value = str(path)
            view.source(s, True)
            self.assertEqual(s.confirm.call_count, 4)
            self.assertNotIn("other", path.read_text())
            subprocess.run([sys.executable, "-I", path], check=True)
        self.assertFalse(view.workspace.request({"op": "source"})["ok"])

    def test_date_export_and_release(self):
        s = self.screen
        view = self.view("datetime", "date")
        view.args = [2024, 2, 29]
        view.label = "original"
        view.run(s)
        s.ask.return_value = "replace"
        view.method_choice(s)
        view.kwargs = {"year": 2028}
        view.label = "later"
        view.run(s)
        self.assertIn("2028-02-29", view.result["preview"]["text"])
        s.choose.return_value = 0
        view.pick(s)
        self.assertEqual(view.result["label"], "original")
        view.clear(s, "release")
        self.assertEqual([item["label"] for item in view.objects], ["later"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "replay.py")
            s.ask.return_value = str(path)
            view.source(s, True)
            self.assertNotIn("2025", path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with path.open("a") as file:
                file.write("\nprint(original, later)\n")
            view.source(s, True)
            self.assertIn("Could not create", s.message)
            replay = subprocess.check_output([sys.executable, "-I", path], text=True)
            self.assertEqual(replay.strip(), "2024-02-29 2028-02-29")
        view.clear(s, "reset")
        self.assertFalse(view.objects)

    def test_append_retained_value_and_revoke_session(self):
        s = self.screen
        view = self.view("collections", "Counter")
        s.confirm_library.return_value = "session"
        view.args = [["pear", "pear"]]
        view.run(s)
        s.choose.return_value = 0
        view.pick(s, True)
        view.run(s)
        self.assertEqual(len(view.objects), 2)
        self.assertIn("pear", str(view.result["preview"]))
        s.confirm_library.assert_called_once()
        view.clear(s, "revoke")
        view.pick(s, True)
        view.run(s)
        self.assertEqual(s.confirm_library.call_count, 2)

    def test_function_review_names_operations_and_recovers_from_collision(self):
        s = self.screen
        s.cols = 38
        view = self.view("datetime", "date")
        view.args = [2024, 2, 29]
        view.run(s)
        s.ask.return_value = "replace"
        view.method_choice(s)
        view.kwargs = {"year": 2028}
        view.run(s)
        s.choose.side_effect = [0, 1, 4, 0]
        s.dialog.return_value = True
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path("app.py").write_text("existing")
            s.ask.side_effect = ["move_date", "year", "app.py", "dates.py"]
            view.function(s)
            self.assertEqual(Path("app.py").read_text(), "existing")
            self.assertTrue(Path("dates.py").is_file())
            source = Path("dates.py").read_text()
            self.assertIn("def move_date(year: int = 2028)", source)
            self.assertIn("result_1.replace(year=year)", source)
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    (
                        "import runpy; f = runpy.run_path('dates.py')['move_date']; "
                        "assert f() == '2028-02-29' and f(2032) == '2032-02-29'"
                    ),
                ],
                check=True,
            )
        choices = s.choose.call_args_list[-1].args[1]
        self.assertIn("datetime.date", choices[1])
        self.assertIn("result_1.replace", choices[4])
        self.assertIn("int", choices[4])
        review = s.dialog.call_args_list[0].args[1]
        self.assertIn("repeats all steps", review[0])
        self.assertIn("defaults", review[1])
        self.assertIn("    result_2 = result_1.replace(year=year)", review)
        self.assertEqual(len(view.objects), 2)
        self.assertIn("Saved dates.py", s.message)
        self.assertIn("F5", s.message)
        self.assertLessEqual(len(s.message), s.cols - 2)
        self.assertEqual(
            view.browser.launcher.saved, [{"module": "dates", "name": "move_date"}]
        )
