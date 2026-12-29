"""Check example inputs against the actual generated wrapper before review."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock

from hug._explorer import Explorer
from hug._flutter_adapt import _with_example
from hug._flutter_explorer import _Session


class AdaptExampleTests(unittest.TestCase):
    def test_type_mismatch_and_duplicate_names_cannot_be_saved(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            session = _Session(Explorer("math.sqrt"), workspace=Mock())
            session.respond({"action": "describe", "module": "math"})

            def preview(text):
                return session.respond(
                    {
                        "action": "adapt",
                        "module": "math",
                        "symbol": "sqrt",
                        "example": {"inputs_json": text, "expected_json": "3"},
                    }
                )

            for text, reason in [
                ('{"x":"9"}', "float"),
                ('{"x":true}', "float"),
                ('{"x":null}', "float"),
                ('{"x":4,"x":9}', "Duplicate"),
            ]:
                with self.subTest(text=text):
                    old = preview('{"x":9}')
                    reply = preview(text)
                    self.assertNotIn("review", reply)
                    self.assertIn(reason, reply["error"])
                    self.assertIn(
                        "error",
                        session.respond(
                            {"action": "save_adapt", "review": old["review"]}
                        ),
                    )
            self.assertFalse(list(Path.cwd().iterdir()))
            session.workspace.request.assert_not_called()

    def test_generated_types_and_keyword_only_choices(self):
        source = (
            "def label(s: str, flag: bool = True, *, n: int | None = None, "
            "mode: Literal['a', 'b'] = 'a') -> str:\n    pass\n"
        )
        for key, value in [("s", 1), ("flag", "false"), ("n", False), ("mode", "A")]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                _with_example(source, {"s": "test", key: value}, "test")
        inputs = {"s": "test", "flag": False, "n": None, "mode": "b"}
        self.assertIn(
            "flag=False, n=None, mode='b'", _with_example(source, inputs, "test")
        )
