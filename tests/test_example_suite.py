"""Installed authoring and replay on disposable standalone projects."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

ALL = all(
    importlib.util.find_spec(module) for module in ("curses", "hug_flutter", "mcp")
)
SCRIPT = """from pathlib import Path
Path({marker!r}).touch()
def quote(labels: list[str]):
    return {{"items": labels, "count": len(labels)}}
"""
DRAFT = 'Sample\n["a","--help"]\n{"items":["a","--help"],"count":2}\n'
SAVE = "APPROVE\nSAVE\n"


class ExampleSuite(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "parcel.py"
        self.stub = self.script.with_suffix(".pyi")
        self.fixture = self.root / "parcel.quote.hug.json"
        self.marker = self.root / "imported"
        self.script.write_text(SCRIPT.format(marker=str(self.marker)))

    def invoke(self, *args, keys="", status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            input=keys,
            timeout=60,
            check=False,
        )
        output = result.stdout + result.stderr
        self.assertNotIn("CANARY", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(result.returncode, status, output)
        return output

    def author(self, keys, status=0):
        return self.invoke("example", "parcel.py:quote", keys=keys, status=status)

    def replay(self, *options, status=0):
        output = self.invoke(
            "test",
            "parcel.py:quote",
            "--interfaces",
            *options,
            status=status,
        )
        self.assertNotIn("Sample", output)
        self.assertNotIn("--help", output)
        return json.loads(output) if options else output

    def test_observe_edit_and_separate_decisions(self):
        draft = DRAFT.replace('"count":2', '"count":3')
        keys = draft + '\nRUN\nEDIT\n{"items":["a","--help"],"count":2}\n'
        output = self.author(keys + "\n" + SAVE)
        self.assertIn("FAIL Observed", output)
        self.assertIn("withheld", output)
        self.assertNotIn("PASS Observed", output)
        self.assertEqual(
            json.loads(self.fixture.read_text())["cases"][0]["expect"]["count"], 2
        )
        self.assertIn("3 passed, 0 failed", self.replay())

    def test_no_automatic_save_or_execution(self):
        for answer in ("", "SAVE\n", "APPROVE\n", "EDIT\n2\n\nSAVE\n"):
            self.author(DRAFT + "\n\n" + answer, 1)
            self.assertFalse(self.fixture.exists())
        self.author(DRAFT + "\n\n" + SAVE)
        self.assertFalse(self.replay("--plan")["executed"])
        self.assertFalse(self.marker.exists())
        original = self.fixture.read_bytes()
        self.author(DRAFT + "\nRUN\n" + SAVE, 2)
        self.assertEqual(self.fixture.read_bytes(), original)
        self.assertFalse(self.marker.exists())

    def test_sensitive_and_malformed_data_never_run(self):
        for draft in (
            'Sample\n["Bearer CANARY"]\n2\n',
            'Sample\n["one"]\n{"x":{"password":"CANARY"}}\n',
            'Sample\n["one"]\n{"x":2,"x":3}\n',
            'Sample\n["one"]\n[1e400]\n',
            "Sample\n[2]\n2\n",
            "Sample\n[]\n0\n",
        ):
            self.author(draft + "\nRUN\n" + SAVE, 2)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.fixture.exists())

    def test_adjacent_stub_and_stale_signature(self):
        self.script.write_text("def quote(weight): return weight * 2\n")
        self.stub.write_text(
            'raise RuntimeError("CANARY")\ndef quote(weight: int) -> int: ...\n'
        )
        output = self.author("Sample\n2\n4\n\nRUN\n" + SAVE)
        self.assertIn("'weight' ('int')", output)
        self.assertIn("PASS Observed", output)
        self.assertIn("3 passed, 0 failed", self.replay())
        self.stub.write_text("def quote(other: int) -> int: ...\n")
        self.assertIn("matching adjacent stub", self.replay(status=2))
        self.assertNotIn("Example name", self.author("", 2))

    def test_stale_fixture_after_run(self):
        self.script.write_text(
            f'from pathlib import Path\ndef quote(n: int):\n    Path({str(self.fixture)!r}).write_text("CANARY")\n    return n\n'
        )
        self.assertIn("changed", self.author("SUITE Sample\n2\n2\n\nRUN\n" + SAVE, 2))
        self.assertEqual(self.fixture.read_text(), "CANARY")

    def test_provider_cannot_be_selected(self):
        self.script.write_text(
            'import hug\ndef quote(request: str): return request\n@hug.get("/home", provide={"_actor":quote})\ndef home(_actor): return _actor\n'
        )
        self.assertNotIn("Example name", self.author("", 2))

    @unittest.skipUnless(ALL, "needs curses, hug[app] and hug[mcp-sdk]")
    def test_seven_interface_regression_and_restoration(self):
        self.author(DRAFT + "ALL\n\n" + SAVE)
        original = self.script.read_text()
        for code, status in (
            (original, 0),
            (original.replace("len(labels)", "len(labels)+1"), 1),
            (original, 0),
        ):
            self.script.write_text(code)
            result = self.replay(status=status)
            for adapter in (
                "python",
                "cli",
                "http",
                "tui",
                "flutter",
                "flutter_web",
                "mcp",
            ):
                self.assertIn(
                    f"case 1 {adapter}: {'FAIL' if status else 'PASS'}", result
                )

    def test_reopen_edit_preserves_other_cases_and_trailing_docs(self):
        self.author(DRAFT + "\n\n" + SAVE)
        original = self.fixture.read_bytes().rstrip()[:-1] + b', "docs":"CANARY ]"}\r\n'
        self.fixture.write_bytes(original)
        self.author('Next\n["z"]\n{"items":["z"],"count":1}\n\n\n' + SAVE)
        previous = self.fixture.read_bytes()
        report = self.author('OPEN Next\n\nEDIT\n{"items":["z"],"count":5}\n\n' + SAVE)
        self.assertIn("Reopened", report)
        self.assertIn("Replace", report)
        self.assertEqual(
            self.fixture.read_bytes(), previous.replace(b'"count": 1', b'"count": 5')
        )
        self.assertFalse(self.marker.exists())

    def test_scalar_edit_requires_fresh_approval(self):
        self.script.write_text("def quote(n: int): return n + 1\n")
        keys = "Two\n2\n2\nRUN\nEDIT\n3\n\n"
        self.author(keys + "SAVE\n", 1)
        path = self.root / "parcel.quote.examples.json"
        self.assertFalse(path.exists())
        output = self.author(keys + SAVE)
        self.assertIn("FAIL Observed", output)
        self.assertEqual(
            json.loads(path.read_text())["cases"][0]["expectation"]["value"], 3
        )

    def test_unexpected_nested_output_is_withheld(self):
        self.script.write_text('def quote(n: int): return {"x":["CANARY"]}\n')
        output = self.author('Sample\n2\n{"x":["a"]}\n\nRUN\nno\n', 1)
        self.assertIn("withheld", output)
        self.assertFalse(self.fixture.exists())

    def test_scalar_authoring_uses_catalog_text_guards(self):
        self.script.write_text("def quote(text: str): return text\n")
        for value in ("https://example.org/", "[note]hello"):
            result = value if value.startswith("https") else "\\" + value
            label = "Origin" if value == result else "Markup"
            self.author(
                f"{label}\n{json.dumps(value)}\n{json.dumps(result)}\n\n" + SAVE
            )
        for value in (
            "https://example.org/?q=CANARY",
            "https://elsewhere.invalid/",
            r"C:\CANARY",
        ):
            self.author(f"Other\n{json.dumps(value)}\n2\nRUN\n" + SAVE, 2)
        self.assertFalse(self.fixture.exists())

    def test_nullable_choices_preserve_omission_null_and_values(self):
        self.script.write_text(
            "from typing import Literal\n"
            "def quote(n: int | None = 7, text: str | None = 'abc', "
            "enabled: bool | None = True, scale: float | None = 1.5, "
            "mode: Literal['short', 'long'] | None = 'short'):\n"
            "    return [n, text, enabled, scale, mode]\n"
        )
        adapters = "ALL" if ALL else "python cli http"
        for label, values, expected in (
            ("Default", [""] * 5, [7, "abc", True, 1.5, "short"]),
            ("Null", ["null"] * 5, [None] * 5),
            (
                "Set",
                ["0", '"de_DE"', "false", "2", '"long"'],
                [0, "de_DE", False, 2, "long"],
            ),
        ):
            lines = [
                "SUITE " + label,
                *values,
                json.dumps(expected),
                adapters,
                "",
                SAVE,
            ]
            self.author("\n".join(lines))
        self.author("OPEN Null\n\n" + SAVE)
        default, null, supplied = json.loads(self.fixture.read_text())["cases"]
        self.assertEqual(default["inputs"], {})
        self.assertEqual(null["inputs"], dict.fromkeys(supplied["inputs"]))
        self.assertIn(f"{21 if ALL else 9} passed, 0 failed", self.replay())

    def test_unsupported_parameter_before_values_and_invalid_choices(self):
        self.script.write_text("def quote(n: int, payload: bytes): pass\n")
        output = self.author("SUITE Demo\n", 2)
        self.assertIn("'payload'", output)
        self.assertNotIn("'n' ('int')", output)
        self.script.write_text(
            "from typing import Literal\n"
            "def quote(n: int | None, mode: Literal['a', 'b']): pass\n"
        )
        for n, mode, key in (
            ("true", '"a"', "n"),
            ("1", '"c"', "mode"),
            ("1", "null", "mode"),
        ):
            output = self.author(f"SUITE Demo\n{n}\n{mode}\n0\nALL\nRUN\n" + SAVE, 2)
            self.assertIn(f"Match '{key}'", output)
            self.assertNotIn("Trust this", output)
        self.assertFalse(self.fixture.exists())

    def test_python_tuple_diagnostic_is_value_free_and_keeps_strict_comparison(self):
        self.script.write_text("def quote(n: int): return (n, n+1)\n")
        self.author("SUITE Demo\n35821\n[35821, 35822]\npython http\nRUN\n" + SAVE)
        text = self.replay(status=1)
        report = self.replay("--json", status=1)
        failures = [row for row in report["checks"] if row["status"] == "failed"]
        (failure,) = failures
        self.assertEqual(failure["adapter"], "python")
        self.assertIn("tuple", failure["reason"])
        self.assertIn("list", failure["reason"])
        self.assertIn("--result items", failure["reason"])
        self.assertIn(failure["reason"], text)
        del report["revision"]  # A digest may contain any digits.
        self.assertNotIn("3582", text + json.dumps(report))
        self.script.write_text("def quote(n: int): return [n, n+1]\n")
        self.assertIn("2 passed", self.replay())

    def test_currency_spacing_is_exact_and_still_screened(self):
        self.script.write_text('def quote(n: str): return n + "\\u00a0€"\n')
        for unsafe in ("Bearer\u00a0CANARY", "1\u200b€"):
            self.author(f'SUITE Demo\n"1"\n{json.dumps(unsafe)}\n\nRUN\n' + SAVE, 2)
        self.author('SUITE Demo\n"1"\n"1\\u00a0€"\n\n\n' + SAVE)
        self.assertIn("3 passed, 0 failed", self.replay())
        self.script.write_text('def quote(n: str): return n + " €"\n')
        self.assertIn("3 failed", self.replay(status=1))
