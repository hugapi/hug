"""Long recorded text can become a required input without a public default."""

import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._workspace import Workspace

from test_fixture_sessions import ALL, SEVEN
from test_runtime import HUG


class WorkflowText(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        )
        self.workspace = Workspace()
        self.addCleanup(self.workspace.close)

    def request(self, op, ok=True, **fields):
        reply = self.workspace.request(dict(op=op, **fields))
        self.assertEqual(reply["ok"], ok, reply)
        return reply

    def call(self, module, name, *args):
        result = self.request(
            "call", module=module, name=name, args=args, approval="once"
        )["result"]
        return {"$ref": result["token"]}

    def test_long_keyword_document_without_optional_packages(self):
        document = json.dumps({"market": "orchard " * 8192})
        self.request(
            "call", module="json", name="loads", kwargs={"s": document}, approval="once"
        )
        options = self.request("function_options")["options"]
        (item,) = options["inputs"]
        self.assertEqual(item["label"], "result_1 · s")
        self.assertNotIn("orchard", str(options))
        self.assertLess(len(item["default"]), 64)
        preview = self.request(
            "function_preview",
            name="parse",
            parameters={item["id"]: "text"},
            require_inputs=True,
            revision=options["revision"],
            projection="raw",
            result="result_1",
        )
        self.assertIn("json.loads(s=text)", preview["source"])
        self.assertNotIn("orchard", preview["source"])

    def test_only_named_occurrences_are_removed(self):
        short = "é" * 254
        long = "é" * 255
        self.call("builtins", "list", [short, long, long])
        options = self.request("function_options")["options"]
        first, second, third = options["inputs"]
        self.assertEqual(first["default"], repr(short))
        self.assertNotIn("required_only", first)
        self.assertTrue(second["required_only"])
        self.assertNotIn(long, str(options))
        plan = {
            "name": "labels",
            "parameters": {second["id"]: "label"},
            "revision": options["revision"],
            "projection": "raw",
            "result": "result_1",
        }
        error = self.request("function_preview", False, **plan)["error"]
        self.assertIn("Require named inputs", error)
        self.assertIn("Preview without defaults", error)
        self.assertNotIn(long, error)
        plan["require_inputs"] = True
        self.request("function_preview", False, expected_json="[]", **plan)
        source = self.request("function_preview", **plan)["source"]
        self.assertIn(f"list([{short!r}, label, {long!r}])", source)
        plan["parameters"][third["id"]] = "other"
        preview = self.request("function_preview", **plan)
        self.assertNotIn(long, preview["source"])
        plan["require_inputs"] = False
        self.request(
            "save_function",
            False,
            filename="labels.py",
            digest=preview["digest"],
            **plan,
        )
        self.assertFalse(Path("labels.py").exists())

    def test_escaped_text_and_input_limits(self):
        value = "\n" * 128
        self.call("builtins", "list", [value] * 101)
        options = self.request("function_options")["options"]
        self.assertEqual(len(options["inputs"]), 100)
        self.assertEqual(
            options["inputs"][0]["default"], "Required only · 128 characters"
        )
        self.assertTrue(all(item["required_only"] for item in options["inputs"]))
        error = self.request(
            "function_preview",
            False,
            name="lines",
            parameters={str(i): f"line{i}" for i in range(1, 34)},
            revision=options["revision"],
            projection="raw",
            result="result_1",
            require_inputs=True,
        )["error"]
        self.assertIn("32", error)

    @unittest.skipUnless(
        ALL and importlib.util.find_spec("pandas"), "needs pandas and seven adapters"
    )
    def test_market_with_a_second_document_on_seven_adapters(self):
        def document(pears):
            rows = [{"item": "apples", "units": 4}, {"item": "pears", "units": pears}]
            return json.dumps({"rows": rows, "notes": "orchard " * 80})

        market = self.call("json", "loads", document(6))
        rows = self.call("operator", "getitem", market, "rows")
        table = self.call("pandas", "DataFrame", rows)
        units = self.call("operator", "getitem", table, "units")
        self.request("invoke", token=units["$ref"], name="mean", approval="once")
        options = self.request("function_options")["options"]
        text = options["inputs"][0]
        self.assertEqual(text["operation"], "json.loads")
        self.assertEqual(text["type"], "str")
        self.assertNotIn("orchard", str(options))
        # The raw pandas mean is a NumPy scalar. Choose a portable return format.
        plan = {
            "name": "average",
            "parameters": {text["id"]: "text"},
            "require_inputs": True,
            "revision": options["revision"],
            "projection": "text",
            "result": "result_5",
        }
        preview = self.request("function_preview", **plan)
        self.assertIn("def average(text: str)", preview["source"])
        self.assertNotIn("orchard", preview["source"])
        self.request(
            "save_function", filename="market.py", digest=preview["digest"], **plan
        )
        self.workspace.close()
        cases = [
            {
                "name": "Pears",
                "inputs": {"text": document(10)},
                "expect": "7.0",
                "adapters": SEVEN,
            }
        ]
        Path("market.average.hug.json").write_text(
            json.dumps({"version": 1, "cases": cases})
        )
        report = subprocess.run(
            [HUG, "test", "market.py:average", "--interfaces", "--json"],
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        self.assertEqual(report.returncode, 0, report)
        data = json.loads(report.stdout)
        self.assertEqual(data["counts"]["passed"], 7)
        self.assertCountEqual(
            [row["adapter"] for row in data["checks"] if row["status"] == "passed"],
            SEVEN,
        )
