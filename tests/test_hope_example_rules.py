"""An executable example on a saved adaptation is independent of its rules."""

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import Mock


@unittest.skipUnless(find_spec("hug"), "requires installed Hug")
class ExampleRules(unittest.TestCase):
    def test_example_changes_the_check_but_not_the_operation(self):
        from hug._explorer import Explorer
        from hug._flutter_explorer import _Session

        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        session = _Session(Explorer("math.sqrt"), workspace=Mock())
        session.respond({"action": "describe", "module": "math"})
        request = {"action": "adapt", "module": "math", "symbol": "sqrt"}
        plain = session.respond(request)["source"]
        cli = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")

        def invoke(*args, status=0):
            result = subprocess.run(
                [cli, *args],
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, status, result)
            return result.stdout.strip()

        for expected, status in ((3.0, 0), (123.0, 1)):
            with self.subTest(expected=expected):
                draft = session.respond(
                    dict(request, example={"inputs": {"x": 9.0}, "expected": expected})
                )
                saved = session.respond(
                    {"action": "save_adapt", "review": draft["review"]}
                )
                path = Path(saved["saved"])
                tree = ast.parse(path.read_text())
                # The only additions are the example and its import.
                imported, function = tree.body
                self.assertEqual(ast.unparse(imported), "import hug")
                self.assertEqual(len(function.decorator_list), 1)
                self.assertEqual(
                    ast.unparse(function.decorator_list.pop()),
                    f"hug.example(x=9.0).returns({expected})",
                )
                self.assertEqual(ast.dump(function), ast.dump(ast.parse(plain).body[0]))
                self.assertIn(
                    f"1 examples, {status} failed",
                    invoke("test", "sqrt", status=status),
                )
                for value, answer in (("0", "0.0"), ("9", "3.0"), ("144", "12.0")):
                    self.assertEqual(invoke("run", "sqrt", value), answer)
                path.unlink()
