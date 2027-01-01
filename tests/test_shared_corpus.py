"""Every interface gives one function the same meaning. See tests/corpus."""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Annotated, Literal

import hug._native

import hug

RUN = Path(__file__).resolve().parent / "corpus/run.py"


class SharedCorpus(unittest.TestCase):
    def corpus(self, *args):
        result = subprocess.run(
            [sys.executable, "-I", RUN, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
            check=False,
        )
        self.assertEqual(
            result.returncode, 0, result.stdout[-6000:] + result.stderr[-2000:]
        )
        return result.stdout

    def test_every_installed_interface(self):
        output = self.corpus("--rounds", "60")
        for name in ("command", "cli", "http", "managed", "static spelling"):
            self.assertIn(f"{name}: ", output)
        self.assertEqual("\nmcp: " in output, bool(importlib.util.find_spec("mcp")))

    def test_an_unlisted_difference_fails(self):
        # The check itself has to notice a parser that drifts.
        script = f"""
import runpy, sys
sys.argv = ["run", "command"]
import _hug_cli._launch
_hug_cli._launch.read_text = lambda kind, text, **_: int(text) if kind == "int" else text
runpy.run_path({str(RUN)!r}, run_name="__main__")
"""
        result = subprocess.run(
            [sys.executable, "-I", "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("--count=1_000", result.stdout)


class IntegersBeyond64Bits(unittest.TestCase):
    """The binder carries these as text, which no other field may accept."""

    def run_default(self, annotation, value):
        group = hug.Group()

        @group.cli("probe", output="json")
        def probe(
            *, item: Annotated[annotation, hug.Option(default_factory=lambda: value)]
        ) -> str:
            return repr(item)

        result = hug.CliRunner(group).invoke(["probe"])
        return result.exit_code, result.stdout.strip()

    def test_defaults_keep_their_type(self):
        self.assertEqual(self.run_default(int, 2**70), (0, f'"{2**70}"'))
        self.assertEqual(self.run_default(list[int], [2**70]), (0, f'"[{2**70}]"'))
        for annotation in (str, Literal["1180591620717411303424", "other"]):
            self.assertEqual(self.run_default(annotation, 2**70), (2, ""))
        self.assertEqual(self.run_default(list[str], [2**70]), (2, ""))

    def test_bounds(self):
        class Big(int):
            def __str__(self):
                return "other"

        rule = hug._native.ScalarRule
        whole = rule("int", '{"ge": 0}')
        for value in (2**70, Big(2**70), 0):
            self.assertTrue(whole.accepts(value))
        for value in (-(2**70), Big(-(2**70)), "1", 1.0, True):
            self.assertFalse(whole.accepts(value))
        self.assertFalse(rule("str", '{"min": 1, "max": 50}').accepts(2**70))
        self.assertTrue(rule("float", '{"ge": 0}').accepts(2**70))
        self.assertFalse(rule("float", '{"ge": 0}').accepts(-(2**70)))


if __name__ == "__main__":
    unittest.main()
