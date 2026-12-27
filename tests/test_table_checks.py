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
    def test_peer_audience_and_link_are_explicit_without_importing(self):
        base = """
import hug
from pathlib import Path
Path("imported").touch()
def save(): pass
def recent(): return []
@hug.page('/')
def page():
    entry = hug.form(save)
    return hug.column(entry, hug.table(recent, columns=['note'], OPTIONS))
"""
        event = "refresh_on=entry.success, "
        audience = "notify_peers='team-1'"
        self.assertEqual(self.check(base.replace("OPTIONS", event + audience)), [])
        for options in (
            audience,
            event + "notify_peers=True",
            event + "notify_peers='private detail'",
            event + "notify_peers=''",
            event + audience + ", refresh_every=30",
        ):
            (diagnostic,) = self.check(base.replace("OPTIONS", options), 1)
            self.assertEqual(diagnostic["code"], "HUG-TABLE-004")
            self.assertNotIn("private detail", str(diagnostic))
        (unresolved,) = self.check(
            base.replace("OPTIONS", event + "notify_peers=audience()"), 1
        )
        self.assertEqual(unresolved["code"], "HUG-TABLE-005")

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
            ("refresh_every", "4_294_967_296", "003", "error"),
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
            "refresh_every=2_000_000_000_000_000_000_000",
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
            "def panel(add, edit): return hug.table(rows, refresh_on=(add.success, edit.success))",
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

    def test_two_writers_and_one_reader(self):
        source = """import hug
@hug.page("/")
def page():
    add = hug.form(record)
    edit = hug.form(correct)
    feed = hug.table(rows, refresh_on=(add.success, edit.success))
    return hug.column(add, feed, edit)
"""
        self.assertEqual(self.check(source), [])
        for bad in ("missing.success", "invoke()"):
            (finding,) = self.check(source.replace("edit.success", bad), strict=False)
            self.assertEqual(finding["code"], "HUG-TABLE-005")
        for bad in ("()", "(add.success, add.success)", "(add.success, None)"):
            (finding,) = self.check(
                source.replace("(add.success, edit.success)", bad), 1, strict=False
            )
            self.assertEqual(finding["code"], "HUG-TABLE-004")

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
            "hug.table(rows, page_size=100, refresh_every=4_294_967_295)",
            "hug.table(rows, columns=['name', 'text'], refresh_on=None, invalidate_on=None)",
            "other.table(rows, columns=['_email'], page_size=101)",
            (ROOT / "examples/board/board.py").read_text(encoding="utf-8"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(self.check(source), [])

    def test_generated_board_repeats_one_reader_with_distinct_keys(self):
        source = """import hug
from board import create_post, recent_posts

@hug.page("/")
def home():
    composer = hug.form(create_post)
    return hug.column(
        composer,
        hug.table(recent_posts, key="recent_posts_1", columns=["text"], page_size=20, refresh_on=composer.success),
        hug.row(
            hug.table(recent_posts, key="recent_posts_2", columns=["text"], page_size=10),
        ),
    )
"""
        self.assertEqual(self.check(source), [])
        for old, new, code in (
            ('"recent_posts_2"', '"recent_posts_1"', "002"),
            ('key="recent_posts_1", ', "", "003"),
            ('key="recent_posts_2", ', "", "003"),
        ):
            with self.subTest(old=old):
                (item,) = self.check(source.replace(old, new), 1, strict=False)
                self.assertEqual(item["code"], "HUG-KEY-" + code)
                self.assertEqual(item["severity"], "error")
                self.assertEqual((item["line"], item["related"]["line"]), (11, 9))

    def test_component_keys_match_keyed_namespaces_and_form_identity(self):
        def board(tree):
            return f"""import hug
def rows(): return []
def save(text: str): pass
@hug.page("/")
def home():
    editor = hug.form(save, key="_email")
    listing = hug.table(rows)
    return {tree}
"""

        for tree in (
            'hug.row(hug.column(listing, key="one"),hug.column(listing, key="two"))',
            'hug.row(hug.table(rows, key="café-1"), hug.table(reader=rows, key="café-2"))',
            'hug.row(hug.column(editor, key="one"),hug.column(hug.form(save, key="_email"), key="two"))',
            'hug.row(hug.table(rows,key="one") if open_now else hug.table(rows,key="one"))',
            "hug.row(*(hug.table(rows,key=k) for k in keys))",
        ):
            with self.subTest(tree=tree):
                self.assertEqual(self.check(board(tree)), [])
        for tree, code in (
            ('hug.row(editor,hug.table(rows,key="_email"))', "002"),
            ('hug.row(hug.column(key="rows"),listing)', "002"),
            ('hug.row(hug.column(key="x"),hug.row(key="x"))', "002"),
            ("hug.row(listing,hug.table(reader=rows,key=None))", "003"),
            ('hug.row(hug.form(rows),hug.table(rows,key="other"))', "003"),
            ('hug.row(hug.column(editor,key="a"),hug.column(editor,key="b"))', "003"),
        ):
            with self.subTest(tree=tree):
                (issue,) = self.check(board(tree), 1)
                self.assertEqual(issue["code"], "HUG-KEY-" + code)
                self.assertIsNotNone(issue["related"])

    def test_unicode_key_segments_follow_python_alphanumeric_rules(self):
        for key in (
            "Δοκιμή",
            "café",
            "木",
            "notes_١-Ⅷ½",
            "left\u0345",  # Alphabetic combining mark, not a Python letter.
            "cafe\u0301",
            "a.b",
        ):
            with self.subTest(key=key):
                source = (
                    'import hug\n@hug.page("/")\ndef home():\n'
                    f'    return hug.column(hug.heading("Title"), key={key!r})\n'
                )
                valid = all(c.isalnum() or c in "_-" for c in key)
                findings = self.check(source, 0 if valid else 1)
                self.assertEqual(
                    [item["code"] for item in findings],
                    [] if valid else ["HUG-KEY-001"],
                )

    def test_dynamic_keys_and_bad_literals_never_leak_values(self):
        source = """import hug
@hug.page("/")
def home():
    table = hug.table(rows, key=KEY)
    return hug.row(hug.column(table,key="a"),hug.column(table,key="b"))
"""
        for literal in ('""', '"_email.hidden"', '"a b"', "12", "True", "[]"):
            with self.subTest(literal=literal):
                (issue,) = self.check(source.replace("KEY", literal), 1, strict=False)
                self.assertEqual(issue["code"], "HUG-KEY-001")
                self.assertEqual(issue["line"], 4)
        computed = source.replace("KEY", "get_key()")
        (issue,) = self.check(computed, strict=False)
        self.assertEqual(issue["code"], "HUG-KEY-004")
        self.assertEqual(issue["severity"], "unresolved")
        self.assertEqual([issue], self.check(computed, 1))

    def test_named_table_events_resolve_only_against_the_placed_form(self):
        source = """import hug
@hug.page("/")
def home():
    writer = hug.form(save)
    active = hug.table(rows, key="open", refresh_on=writer.success)
    history = hug.table(rows, key="past", invalidate_on=writer.success)
    return hug.row(hug.column(active), hug.column(writer, history))
"""
        self.assertEqual(self.check(source), [])
        dynamic = source.replace('key="open"', "key=selected_key()")
        (issue,) = self.check(dynamic, strict=False)
        self.assertEqual(issue["code"], "HUG-KEY-004")
        conflict = source.replace(
            "refresh_on=writer.success",
            "refresh_on=writer.success, invalidate_on=writer.success",
        )
        (issue,) = self.check(conflict, 1)
        self.assertEqual(issue["code"], "HUG-TABLE-004")
        for edit in (
            "writer = hug.form(other)",
            "writer = other",
            "if enabled: writer = hug.form(other)",
            "update(writer)",
        ):
            with self.subTest(edit=edit):
                changed = source.replace("    return", f"    {edit}\n    return")
                findings = self.check(changed, strict=False)
                self.assertEqual([d["code"] for d in findings], ["HUG-TABLE-005"] * 2)
        for value in ("alias", "wrap(active)", "active if enabled else other"):
            with self.subTest(value=value):
                changed = source.replace("column(active)", f"column({value})")
                (issue,) = self.check(changed, 1)
                self.assertEqual((issue["code"], issue["line"]), ("HUG-TABLE-005", 5))
