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

    def test_async_inputs_keep_the_library_operation_and_replay(self):
        self.request(
            "call",
            module="asyncio",
            name="sleep",
            args=[0],
            kwargs={"result": "café"},
            approval="once",
            label="answer",
        )
        options = self.request("function_options")["options"]
        self.assertEqual(
            [(i["operation"], i["label"]) for i in options["inputs"]],
            [
                ("asyncio.sleep", "answer · argument 1"),
                ("asyncio.sleep", "answer · result"),
            ],
        )
        preview = self.request(
            "function_preview",
            name="echo",
            parameters={"2": "word"},
            projection="raw",
            result="answer",
            revision=options["revision"],
        )
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                preview["source"] + "assert echo() == 'café' and echo('tea') == 'tea'",
            ],
            check=True,
            timeout=10,
        )

    def test_required_parameters_leave_the_recorded_values_out_of_the_file(self):
        plan = self.plan() | {
            "parameters": {"1": "first", "2": "second", "4": "limit"},
            "require_inputs": True,
        }
        for extra in (
            {"expected_json": "null"},
            {"parameters": {}},
            {"require_inputs": "false"},
        ):
            self.request("function_preview", False, **(plan | extra))
        preview = self.request("function_preview", **plan)
        self.assertNotIn("café", preview["source"])
        self.assertIn("[first, second, 'tea']", preview["source"])
        plan.update(filename="app.py", digest=preview["digest"])
        self.request("save_function", False, **(plan | {"require_inputs": False}))
        self.assertFalse(Path("app.py").exists())
        self.request("save_function", **plan)
        self.assertEqual(Path("app.py").read_text(), preview["source"])
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """import inspect, runpy
popular = runpy.run_path("app.py")["popular"]
assert all(p.default is p.empty for p in inspect.signature(popular).parameters.values())
assert popular("mint", "mint", 1) == [("mint", 2)]
""",
            ],
            check=True,
            timeout=10,
        )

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

    def test_only_the_reviewed_prefix_can_become_a_function(self):
        row = self.request(
            "call", module="builtins", name="dict", label="row", approval="once"
        )["result"]["token"]
        call = {"token": row, "name": "update", "approval": "once"}
        self.request("invoke", **call, args=[{"before": 1}])
        self.request("invoke", False, **call, args=[[["changed", 2], ["private"]]])
        self.request("invoke", **call, args=[{"later": 3}])
        self.assertTrue(self.request("function_options", False)["recoverable"])
        options = self.request("function_options", prefix=True)["options"]
        self.assertTrue(options["prefix"])
        self.assertEqual(options["results"], ["row", "result_2"])
        plan = {
            "name": "earlier",
            "revision": options["revision"],
            "result": "row",
            "projection": "raw",
        }
        self.request("function_preview", False, **plan)
        preview = self.request("function_preview", prefix=True, **plan)
        self.assertIn(
            "Omitted step 3 (row.update raised ValueError) and all later steps (1).",
            preview["source"],
        )
        for value in ("changed", "private", "'later'"):
            self.assertNotIn(value, preview["source"])
        save = dict(plan, filename="completed.py", digest=preview["digest"])
        self.request("save_function", False, **save)
        self.assertFalse(Path("completed.py").exists())
        self.request("save_function", prefix=True, **save)
        source = Path("completed.py").read_text()
        self.assertEqual(source, preview["source"])
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                source + "\nassert earlier() == {'before': 1}",
            ],
            check=True,
        )
        self.request("invoke", **call, args=[{"more": 4}])
        self.request("function_preview", False, prefix=True, **plan)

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
        screen = Mock(cols=80)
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

    def test_offer_only_pre_stop_calls_and_preserve_full_script(self):
        date = self.request(
            "call",
            module="datetime",
            name="date",
            args=[2024, 2, 29],
            approval="once",
            label="day",
        )
        self.request(
            "call",
            module="builtins",
            name="getattr",
            args=[{"$ref": date["result"]["token"]}, "year"],
            approval="once",
        )
        self.request("call", module="math", name="sqrt", args=[81], approval="once")
        original = self.request("source")["source"]
        self.assertIn("Stopped before builtins.getattr", original)
        refused = self.request("function_options", False)
        self.assertTrue(refused["recoverable"] and refused["guarded"])
        self.request("source", False, prefix=True)
        options = self.request("function_options", prefix=True)["options"]
        self.assertEqual(options["results"], ["day"])
        self.assertTrue(options["prefix"])
        self.assertEqual(len(options["inputs"]), 3)
        plan = {
            "revision": options["revision"],
            "result": "day",
            "name": "month_of",
            "projection": "field",
            "field": "month",
            "parameters": {"2": "month"},
        }
        self.request("function_preview", False, **plan)
        review = self.request("function_preview", prefix=True, **plan)
        source = review["source"]
        self.assertIn(
            "Omitted step 2 (replay stop before builtins.getattr) and all later steps (1).",
            source,
        )
        for text in ("'year'", "import builtins", "import math", "sqrt(", "getattr("):
            self.assertNotIn(text, source)
        save = dict(plan, digest=review["digest"], filename="calendar_app.py")
        self.request("save_function", False, **save)
        self.assertFalse(Path("calendar_app.py").exists())
        self.request("save_function", prefix=True, **save)
        self.assertEqual(Path("calendar_app.py").read_text(), source)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                source + "\nassert month_of() == 2 and month_of(3) == 3",
            ],
            check=True,
        )
        self.assertEqual(self.request("source")["source"], original)
        self.request("call", module="math", name="sqrt", args=[16], approval="once")
        self.request("function_preview", False, prefix=True, **plan)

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

    def test_explicit_byte_formats_and_independent_example(self):
        self.request(
            "call",
            module="builtins",
            name="bytes",
            args=[[195, 169]],
            approval="once",
            label="data",
        )
        options = self.request("function_options")["options"]
        plan = {
            "name": "decode",
            "parameters": {"2": "last"},
            "result": "data",
            "revision": options["revision"],
        }
        for projection, expression in [
            ("ascii", "data.decode('ascii')"),
            ("utf-8", "data.decode('utf-8')"),
            ("hex", "data.hex()"),
        ]:
            preview = self.request("function_preview", projection=projection, **plan)
            self.assertIn("return " + expression, preview["source"])
            self.assertNotIn("import hug", preview["source"])
        plan.update(projection="utf-8", expected_json='"é"')
        self.request("function_preview", False, **(plan | {"expected_json": '["é"]'}))
        self.request("function_preview", False, **(plan | {"name": "hug"}))
        for invalid in ("NaN", "1e999", "unquoted", "9223372036854775808"):
            self.request(
                "function_preview", False, **(plan | {"expected_json": invalid})
            )
        precise = self.request(
            "function_preview", **(plan | {"expected_json": "9007199254740993"})
        )
        self.assertIn("returns(9007199254740993)", precise["source"])
        reviewed = self.request("function_preview", **plan)
        self.assertIn("@hug.example(last=169).returns('é')", reviewed["source"])
        save = {"filename": "decoder.py", "digest": reviewed["digest"]}
        self.request(
            "save_function", False, **save, **(plan | {"expected_json": '"wrong"'})
        )
        self.assertFalse(Path("decoder.py").exists())
        self.request("save_function", **save, **plan)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import runpy; f=runpy.run_path('decoder.py')['decode']; assert f()=='é' and f(168)=='è'",
            ],
            check=True,
        )
