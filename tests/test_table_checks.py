"""Black-box source checks for the direct hug.table spelling."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_lsp import HUG

ROOT = Path(__file__).resolve().parents[1]


class TableChecks(unittest.TestCase):
    def check(self, source, status=0, *, strict=True):
        args = [HUG, "check", "--json", "--stdin", "board.py"]
        if strict:
            args.insert(2, "--strict")
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                args,
                cwd=directory,
                env=dict(os.environ, HUG_PYTHON="missing", PATH=""),
                input=source.encode(),
                capture_output=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(list(Path(directory).iterdir()), [])
        self.assertEqual(result.returncode, status, result)
        self.assertEqual(result.stderr, b"")
        self.assertNotIn(b"_email", result.stdout)
        diagnostics = json.loads(result.stdout)["diagnostics"]
        for item in diagnostics:
            self.assertEqual(item["evidence"], "source")
            self.assertTrue(item["correction"])
        return diagnostics

    def test_gui_edits_and_character_ranges(self):
        for option, value, code, severity in (
            ("columns", "'_email'", "001", "error"),
            ("page_size", "101", "002", "error"),
            ("refresh_on", "missing.success", "005", "unresolved"),
        ):
            with self.subTest(option=option):
                argument = f"['text', {value}]" if option == "columns" else value
                line = f"title = '📦'; hug.table(rows, {option}={argument})"
                source = 'from pathlib import Path\nPath("imported").touch()\n' + line
                (finding,) = self.check(source, 1)
                self.assertEqual(finding["code"], "HUG-TABLE-" + code)
                self.assertEqual(finding["severity"], severity)
                self.assertEqual((finding["line"], finding["end_line"]), (3, 3))
                self.assertEqual(
                    line[finding["column"] - 1 : finding["end_column"] - 1], value
                )

    def test_literal_errors_and_related_locations(self):
        for option in [
            "columns='text'",
            "columns=[None]",
            "columns=['   ']",
            "columns={'text'}",
            "page_size=False",
            "page_size=None",
            "page_size=0",
            "page_size=-3",
            "page_size=1.0",
            "page_size=999999999999999999999999999",
            "refresh_every=0",
            "refresh_every=-1",
            "refresh_every=True",
            "refresh_every=2.5",
            "invalidate_on='saved'",
        ]:
            with self.subTest(option=option):
                (finding,) = self.check(f"hug.table(reader, {option})", 1, strict=False)
                self.assertEqual(finding["severity"], "error")
                code = {
                    "columns": "001",
                    "page_size": "002",
                    "refresh_every": "003",
                    "invalidate_on": "004",
                }[option.partition("=")[0]]
                self.assertEqual(finding["code"], "HUG-TABLE-" + code)
        duplicate, conflict = self.check(
            """def board():
    writer = hug.form(create)
    return hug.row(writer, hug.table(rows, columns=[
        'name',
        'name'],
        refresh_on=writer.success,
        invalidate_on=writer.success))
""",
            1,
        )
        for item, code, line in [(duplicate, "001", 5), (conflict, "004", 7)]:
            self.assertEqual(item["code"], "HUG-TABLE-" + code)
            self.assertEqual((item["line"], item["related"]["line"]), (line, line - 1))

    def test_unresolved_without_evaluating_values_or_guessing_across_scopes(self):
        for source in [
            "hug.table(reader, columns=columns())",
            "hug.table(reader, columns=['ok', *extra])",
            "hug.table(reader, page_size=limit)",
            "hug.table(reader, refresh_every=seconds())",
            "hug.table(reader, **options)",
            "hug.table(reader, invalidate_on=missing.success)",
            "writer = hug.form(send)\ndef home(writer): return hug.row(writer, hug.table(rows, refresh_on=writer.success))",
            "writer = hug.form(send)\nwriter = other\nhug.row(writer, hug.table(rows, refresh_on=writer.success))",
            "writer = hug.form(send)\nhug.table(rows, refresh_on=writer.success)",
            "writer = hug.form(send)\nhug.row(writer, hug.column(writer), hug.table(rows, refresh_on=writer.success))",
            "writer = hug.form(send)\nhug.row(hug.column(writer if allowed else other), hug.table(rows, refresh_on=writer.success))",
            "writer = hug.form(send)\nhug.row(hug.column(writer), wrap(hug.column(hug.table(rows, refresh_on=writer.success))))",
            "writer = hug.form(send)\nhug.row(writer, wrap(hug.table(rows, refresh_on=writer.success)))",
            "writer = hug.form(send)\nf = lambda writer: hug.row(writer, hug.table(rows, refresh_on=writer.success))",
            "writer = hug.form(send)\n[hug.row(writer, hug.table(rows, refresh_on=writer.success)) for writer in items]",
        ]:
            with self.subTest(source=source):
                (item,) = self.check(source, strict=False)
                self.assertEqual(item["code"], "HUG-TABLE-005")
                self.assertEqual(item["severity"], "unresolved")

    def test_form_and_readers_in_distinct_columns(self):
        source = """import hug
def library(lend, active, history):
    loan = hug.form(lend)
    return hug.row(
        hug.column(hug.heading('Tools'), hug.table(active, refresh_on=loan.success)),
        hug.column(loan, hug.row(hug.table(history, invalidate_on=loan.success))),
    )
"""
        self.assertEqual(self.check(source), [])

    def test_known_options_and_real_board(self):
        guide = (ROOT / "docs/table-checks.md").read_text(encoding="utf-8")
        for source in [
            guide.split("```python\n", 1)[1].split("```", 1)[0],
            "hug.table(rows, columns=None, page_size=1, refresh_every=None)",
            "hug.table(rows, columns=(), page_size=+100, refresh_every=1)",
            "hug.table(rows, columns=['name', 'text'], refresh_on=None, invalidate_on=None)",
            "other.table(rows, columns=['_email'], page_size=101)",
            (ROOT / "examples/board/board.py").read_text(encoding="utf-8"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(self.check(source), [])
