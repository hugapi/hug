"""Recover data records from bundled fields without importing their owners."""

import ast
import token
import unittest
from unittest.mock import patch

from hug._eligibility import permitted
from hug._explorer import Explorer
from hug._stdlib_inputs import convert_input

from hug import _stdlib


class NamedTupleForms(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def describe(self, module):
        result = self.app.request({"action": "describe", "module": module})
        return {s["name"]: s for s in result["symbols"]}

    def run_form(self, module, name, **values):
        return self.app.request(
            {"action": "run", "module": module, "symbol": name, "values": values}
        )

    def test_match_uses_declared_order_and_integer_controls(self):
        form = self.describe("difflib")["Match"]
        self.assertEqual(form["signature"], "(a: int, b: int, size: int) -> Match")
        self.assertEqual(form["constructor"], "NamedTuple")
        self.assertEqual([p["control"] for p in form["parameters"]], ["integer"] * 3)
        result = self.run_form("difflib", "Match", size="4", b="2", a="1")
        self.assertEqual(result["result"], [1, 2, 4])
        self.assertIn("size", self.run_form("difflib", "Match", b="2", a="1")["error"])

    def test_token_operator_and_bad_position(self):
        forms = self.describe("tokenize")
        self.assertNotIn("_TokenInfo", forms)
        self.assertEqual(forms["TokenInfo"]["constructor"], "_TokenInfo")
        values = {
            "type": str(token.OP),
            "string": "**",
            "start": "[1,1]",
            "end": "[1,3]",
            "line": "x**2",
        }
        result = self.run_form("tokenize", "TokenInfo", **values)
        self.assertEqual(result["result"], [token.OP, "**", [1, 1], [1, 3], "x**2"])
        method = "TokenInfo.exact_type"
        fields = {"new." + k: v for k, v in values.items()}
        for bad in ("[1]", "[1,false]", "{}"):
            reply = self.run_form("tokenize", method, **{**fields, "new.end": bad})
            self.assertIn("new.end", reply["error"])
        self.assertEqual(
            self.run_form("tokenize", method, **fields)["result"], token.DOUBLESTAR
        )
        self.assertEqual(convert_input("tokenize", method, "new.start", [1, 1]), (1, 1))

    def test_decimal_parts(self):
        self.describe("decimal")
        for bad in ("[10]", "[true]", '"12"'):
            reply = self.run_form(
                "decimal", "DecimalTuple", sign="1", digits=bad, exponent="-2"
            )
            self.assertIn("digits", reply["error"])
        reply = self.run_form(
            "decimal", "DecimalTuple", sign="1", digits="[1,2,5,0]", exponent="-2"
        )
        self.assertEqual(reply["result"], [1, [1, 2, 5, 0], -2])
        self.assertEqual(convert_input("decimal", "DecimalTuple", "digits", [0]), (0,))

        special = self.run_form(
            "decimal", "DecimalTuple", sign="0", digits="[]", exponent="n"
        )
        self.assertEqual(special["result"], [0, [], "n"])
        invalid = self.run_form(
            "decimal", "DecimalTuple", sign="0", digits="[1]", exponent="1.5"
        )
        self.assertIn("exponent", invalid["error"])

    def test_argument_records_preserve_null_and_data(self):
        self.describe("inspect")
        fields = {"args": '["price"]', "varargs": "null", "varkw": '"options"'}
        simple = self.run_form("inspect", "Arguments", **fields)
        self.assertEqual(simple["result"], [["price"], None, "options"])
        frame = self.run_form(
            "inspect",
            "ArgInfo",
            args="[]",
            varargs='"args"',
            keywords="null",
            locals='{"x":2}',
        )
        self.assertEqual(frame["result"], [[], "args", None, {"x": 2}])
        more = {"kwonlyargs": "[]", "kwonlydefaults": "null", "annotations": "{}"}
        full = self.run_form("inspect", "FullArgSpec", **fields, **more, defaults="[2]")
        self.assertEqual(full["result"], [*simple["result"], [2], [], None, {}])
        self.assertEqual(convert_input("inspect", "FullArgSpec", "defaults", [2]), (2,))
        for key, value in (("defaults", "{}"), ("varargs", "42")):
            reply = self.run_form(
                "inspect",
                "FullArgSpec",
                **{**fields, **more, "defaults": "null", key: value},
            )
            self.assertIn(key, reply["error"])

    def test_declared_record_does_not_authorize_execution(self):
        with patch("hug._explorer._run") as worker:
            form = self.describe("inspect")["Attribute"]
            self.assertIn("defining_class: type", form["signature"])
            self.assertIn("Browse only", self.run_form("inspect", "Attribute")["error"])
            worker.assert_not_called()
        self.assertFalse(permitted("inspect", "getargvalues"))
        self.assertFalse(permitted("tokenize", "open"))

    def test_no_guess_for_defaults_shadowing_or_other_stubs(self):
        text = "class Match(NamedTuple):\n    a: int\n    b: int"
        for source, origin in (
            (text, "override"),
            (text, "source"),
            (text + " = 1", "typeshed"),
            (text + "\n    a: str", "typeshed"),
            (text + "\n    __new__ = factory", "typeshed"),
            ("@decorated\n" + text, "typeshed"),
            (text.replace("NamedTuple", "NamedTuple, Mixin"), "typeshed"),
        ):
            with self.subTest(source=source, origin=origin):
                tree = ast.parse(source)
                found, _ = _stdlib._declarations(tree.body, origin)
                _stdlib._constructors({"name": "difflib"}, tree, found, origin)
                self.assertFalse(found["Match"]["signature"])
