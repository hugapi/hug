"""A reviewed history becomes a Python app without replay during authoring."""

import contextlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._workspace import Workspace


class FunctionExport(unittest.TestCase):
    def setUp(self):
        self.workspace = Workspace()
        self.addCleanup(self.workspace.close)
        self.enterContext(
            contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        )

    def request(self, op, ok=True, **fields):
        response = self.workspace.request({"op": op, **fields})
        self.assertEqual(response["ok"], ok, response)
        return response

    def plan(self):
        result = self.request(
            "call",
            module="collections",
            name="Counter",
            args=[["café", "café", "tea"]],
            label="counts",
            approval="once",
        )["result"]
        self.request(
            "invoke",
            token=result["token"],
            name="most_common",
            args=[1],
            label="top",
            approval="once",
        )
        options = self.request("function_options")["options"]
        self.assertEqual(
            [i["operation"] for i in options["inputs"]],
            ["collections.Counter"] * 3 + ["counts.most_common"],
        )
        self.assertEqual(options["results"], ["counts", "top"])
        self.assertEqual(options["inputs"][1]["label"], "counts · argument 1[1]")
        return {
            "name": "popular",
            "parameters": {"4": "limit", "2": "drink"},
            "projection": "raw",
            "result": "top",
            "revision": options["revision"],
        }

    def test_save_and_replay(self):
        plan = self.plan()
        preview = self.request("function_preview", **plan)
        self.assertFalse(Path("app.py").exists())
        self.assertIn("['café', drink, 'tea']", preview["source"])
        self.assertIn("top = counts.most_common(limit)", preview["source"])
        plan.update(digest=preview["digest"], filename="app.py")
        for change in (
            {"filename": "collections.py"},
            {"filename": "../test.py"},
            {"result": "counts"},
            {"parameters": {}},
            {"digest": None},
        ):
            self.request("save_function", False, **(plan | change))
        self.request("save_function", **plan)
        self.assertEqual(Path("app.py").read_text(), preview["source"])
        self.request("save_function", False, **plan)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import runpy; f=runpy.run_path('app.py')['popular']; assert f()==[('café',2)]; assert f('tea',2)==[('tea',2),('café',1)]",
            ],
            check=True,
        )
        self.assertNotIn("def popular", self.request("source")["source"])

    def test_review_and_staleness(self):
        self.request("function_options", False)
        plan = self.plan()
        for change in (
            {"name": "collections"},
            {"name": "f():pass"},
            {"parameters": {"1": "top"}},
            {"parameters": {"5": "count"}},
            {"projection": "field", "field": "_private"},
            {"projection": "bad"},
            {"parameters": {"1": "x", "2": "x"}},
        ):
            self.request("function_preview", False, **(plan | change))
        self.request("call", module="math", name="sqrt", args=[9], approval="once")
        self.request("function_preview", False, **plan)

    def test_stopped_call_never_wrapped(self):
        token = self.request(
            "call", module="pathlib", name="Path", args=["chosen.txt"], approval="once"
        )["result"]["token"]
        self.request(
            "invoke", token=token, name="write_text", args=["first"], approval="once"
        )
        Path("chosen.txt").write_text("second")
        self.assertIn("stop", self.request("function_options", False)["error"])
        self.assertEqual(Path("chosen.txt").read_text(), "second")

    def test_terminal_cancel_review_and_export(self):
        from unittest.mock import Mock

        from hug._tui_objects import Objects

        self.plan()
        screen = Mock()
        view = Objects(self.workspace)
        screen.ask.side_effect = ["popular", "count"]
        screen.choose.side_effect = [0, 0, 4, 0]
        screen.dialog.return_value = False
        view.function(screen)
        self.assertFalse(Path("app.py").exists())
        self.assertIn("def popular(count: int = 1):", screen.dialog.call_args.args[1])
        screen.ask.side_effect = ["popular", "count", "app.py"]
        screen.choose.side_effect = [0, 0, 4, 0]
        screen.dialog.return_value = True
        view.function(screen)
        saved = Path("app.py")
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertIn("return top", saved.read_text())
        self.assertIn("hug inspect app.py:popular", screen.message)

    def test_attribute_selection_is_not_a_public_parameter(self):
        date = self.request(
            "call", module="datetime", name="date", args=[2024, 2, 29], approval="once"
        )
        self.request(
            "call",
            module="builtins",
            name="getattr",
            args=[{"$ref": date["result"]["token"]}, "year"],
            approval="once",
        )
        refusal = self.request("function_options", False)
        self.assertIn("explicit replay stop", refusal["error"])

    def test_date_projection(self):
        self.request(
            "call",
            module="datetime",
            name="date",
            args=[2026, 4, 12],
            approval="once",
            label="event",
        )
        revision = self.request("function_options")["options"]["revision"]
        plan = {
            "name": "calendar_day",
            "parameters": {"1": "year"},
            "result": "event",
            "revision": revision,
        }
        text = self.request("function_preview", projection="text", **plan)["source"]
        self.assertIn("return _text(event)", text)
        self.assertIn("year: int = 2026", text)
        field = self.request(
            "function_preview", projection="field", field="month", **plan
        )["source"]
        self.assertIn("return event.month", field)
