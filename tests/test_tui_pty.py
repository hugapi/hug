"""Exercise the installed Linux CLI in a real terminal with no graphical client."""

import importlib.util
import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from contextlib import contextmanager
from pathlib import Path


class Terminal(unittest.TestCase):
    @contextmanager
    def launch(self, target, source="", status=0, *, files=None):
        with tempfile.TemporaryDirectory() as project:
            self.project = Path(project)
            if source:
                Path(project, "app.py").write_text(source)
            for name, content in (files or {}).items():
                Path(project, name).write_text(content)
            master, slave = os.openpty()
            try:
                before = termios.tcgetattr(slave)
                termios.tcsetwinsize(slave, (24, 80))
                with subprocess.Popen(
                    [Path(sys.executable).with_name("hug"), "tui"]
                    + ([] if target is None else [target]),
                    env={
                        "HUG_PYTHON": sys.executable,
                        "TERM": "xterm-256color",
                        "HOME": project,
                        "TMPDIR": project,
                        "LC_ALL": "C.UTF-8",
                    },
                    cwd=project,
                    stdin=slave,
                    stdout=slave,
                    stderr=slave,
                    start_new_session=True,
                ) as process:
                    self.master = master
                    self.pending = b""
                    try:
                        yield process, slave
                        self.assertEqual(process.wait(timeout=5), status)
                        self.assertEqual(termios.tcgetattr(slave), before)
                    finally:
                        if process.poll() is None:
                            process.kill()
            finally:
                os.close(master)
                os.close(slave)

    def send(self, keys):
        os.write(self.master, keys.encode())

    def expect(self, text):
        deadline = time.monotonic() + 8
        while text.encode() not in self.pending:
            delay = deadline - time.monotonic()
            if delay <= 0 or not select.select([self.master], [], [], delay)[0]:
                self.fail(f"Missing {text!r} in {self.pending[-900:]!r}")
            self.pending += os.read(self.master, 65536)
        before, match, self.pending = self.pending.partition(text.encode())
        return before + match

    @unittest.skipUnless(
        importlib.util.find_spec("hug_tasks"), "requires installed hug-tasks"
    )
    def test_task_widget(self):
        source = """import hug
from hug.extensions import Widget

@hug.page("/")
def summary():
    return hug.column(hug.heading("Overview"), Widget("hug-tasks", "task_counts", "Plain count", {"states":{"running":2}}))
"""
        with self.launch("app.py", source):
            self.expect("Running 2")
            self.send("q")
        with self.launch(
            "app.py",
            source,
            files={"pyproject.toml": '[tool.hug.extensions]\ndisabled=["hug-tasks"]'},
        ):
            self.expect("Plain count")
            self.send("q")

    @unittest.skipUnless(
        importlib.util.find_spec("hug_tasks"), "requires installed hug-tasks"
    )
    def test_task_live_progress(self):
        source = Path(__file__).resolve().parents[1] / "extensions/tasks"
        files = {
            name: (source / "examples/dashboard" / name).read_text()
            for name in ("board.py", "live.py", "pyproject.toml")
        }
        with self.launch("live.py", files=files):
            self.expect("No entries on this page.")
            with subprocess.Popen(
                [sys.executable, "-I", source / "tests/activity_worker.py"],
                cwd=self.project,
                stdin=subprocess.PIPE,
                text=True,
            ) as worker:
                try:
                    self.expect("partition")
                    self.expect("27%")
                    worker.stdin.write("\n")
                    worker.stdin.flush()
                    self.expect("63")
                    scope = self.project / ".hug-tasks/scope.json"
                    allowed = scope.read_bytes()
                    scope.unlink()
                    self.expect("No entries on this page.")
                    worker.stdin.write("\n")
                    worker.stdin.flush()
                    self.assertEqual(worker.wait(timeout=8), 0)
                    scope.write_bytes(allowed)
                    self.expect("100%")
                finally:
                    if worker.poll() is None:
                        worker.kill()
            self.send("q")

    @unittest.skipUnless(
        importlib.util.find_spec("hug_tasks"), "requires installed hug-tasks"
    )
    def test_task_board(self):
        sample = (
            Path(__file__).resolve().parents[1] / "extensions/tasks/examples/dashboard"
        )
        files = {
            name: (sample / name).read_text()
            for name in ("board.py", "jobs.py", "pyproject.toml")
        }
        with self.launch("board.py:board", files=files):
            self.expect("Command")
            ids = json.loads(
                subprocess.check_output(
                    [sys.executable, "-I", "jobs.py"], cwd=self.project, timeout=8
                )
            )
            self.send("\t\rcancel " + ids["publish"] + "\r\r")
            self.expect("Cancellation requested")
            row = json.loads(
                subprocess.check_output(
                    [
                        Path(sys.executable).with_name("hug"),
                        "tasks",
                        "inspect",
                        ids["publish"],
                    ],
                    cwd=self.project,
                    timeout=8,
                )
            )
            self.assertEqual(row["state"], "cancelled")
            self.send("q")

    @unittest.skipUnless(
        importlib.util.find_spec("hug_tasks"), "requires installed hug-tasks"
    )
    def test_task_resume(self):
        path = (
            Path(__file__).resolve().parents[1] / "extensions/tasks/examples/manage.py"
        )
        with self.launch("manage", path.read_text()):
            self.expect("Action")
            self.send("\t\rresume\r\r")
            self.expect("3 rows")
            self.send("q")

    @unittest.skipUnless(
        importlib.util.find_spec("hug_tasks"), "requires installed hug-tasks"
    )
    def test_task_report(self):
        path = (
            Path(__file__).resolve().parents[1] / "extensions/tasks/examples/report.py"
        )
        with self.launch("report", path.read_text()):
            self.expect("Rows")
            self.send("\t\r3\r\r")
            self.expect("3 rows")
            self.send("q")

    def test_composed_article(self):
        path = Path(__file__).resolve().parents[1] / "examples/composition/articles.py"
        with self.launch("comments", path.read_text()):
            self.expect("Article Id")
            self.send("\t\r42\r\r")
            self.expect("Comments for article 42")
            self.send("q")

    def test_quit_running_script(self):
        source = (
            'import time\nprint("started", file=open("started", "w"))\ntime.sleep(10)'
        )
        with self.launch("hello.py", files={"hello.py": source}):
            self.expect("Run")
            self.send("\t\r")
            self.expect("Running")
            for _ in range(100):
                if (self.project / "started").exists():
                    break
                time.sleep(0.02)
            self.assertTrue((self.project / "started").exists())
            self.send("q")

    def test_script_run(self):
        with self.launch("hello.py", files={"hello.py": 'print("Hello, world!")\n'}):
            self.expect("Run")
            self.send("\t\r")
            self.expect("Hello, world!")
            self.send("q")

    def test_managed_checkout(self):
        folder = Path(__file__).resolve().parents[1] / "examples/managed_effects"
        files = {name: (folder / name).read_text() for name in ("app.py", "gateway.py")}
        with self.launch("checkout", files=files):
            self.expect("Cents")
            self.send("\t\r501\r")
            self.expect("Reset Cents")
            self.send("\r")
            self.expect("Permission denied.")
            self.assertFalse((self.project / "demo.sqlite3").exists())
            self.send("q")
        with self.launch("checkout", files=files):
            self.expect("Cents")
            self.assertFalse((self.project / "demo.sqlite3").exists())
            self.send("\t\r125\r")
            self.expect("Reset Cents")
            self.send("\r")
            self.expect("Receipt demo-1")
            self.send("q")

    def test_file_calculator_both_operations(self):
        source = Path(__file__).resolve().parents[1] / "examples/six_interfaces/app.py"
        with self.launch("app.py", source.read_text()):
            self.expect("Subtract")
            self.send("\t\r912\r\r23\r\r")
            self.expect("935")
            self.send("\t\r800\r\r23\r\r")
            self.expect("777")
            self.send("q")

    def test_tuple_editor_submits_typed_items(self):
        source = """import hug
@hug.tui()
def add(values: tuple[int, ...]) -> str:
    assert type(values) is tuple and all(type(v) is int for v in values)
    return f"Sum = {sum(values)}"
"""
        with self.launch("app.py", source):
            self.expect("Add")
            self.send("\t\r")
            self.expect("Add item")
            self.send("\r935\r\t\t\r\t\t\r")
            self.expect("Sum = 935")
            self.send("q")

    def test_market_table_and_filtered_export(self):
        market = Path(__file__).resolve().parents[1] / "examples/data_explorer"
        files = {
            name: (market / name).read_text()
            for name in ("explorer.py", "explorer.hug.toml", "sales.csv")
        }
        with self.launch("explorer.py:report", files=files):
            self.expect("Item contains")
            self.send("\t\t\rmug\r")
            self.expect("Reset Item")
            self.send("\t" * 4 + "\r\x15-2\r")
            self.expect("Reset Change")
            self.send("\r\r")
            self.expect("$212 sales")
            self.send("\x1bOF")
            self.expect("Find on page")
            self.expect("Cedar")
            self.expect("132")
            self.expect("Linden")
            self.expect("80")
            self.assertEqual(
                Path(self.project, "selection.csv").read_text().splitlines(),
                [
                    "studio,item,units,price,sales",
                    "Cedar,Mug,11,12,132",
                    "Linden,Mug,8,10,80",
                ],
            )
            self.send("q")

    def test_market_choose_csv_without_sample(self):
        market = Path(__file__).resolve().parents[1] / "examples/data_explorer"
        files = {
            name: (market / name).read_text()
            for name in ("explorer.py", "explorer.hug.toml")
        }
        files["chosen.csv"] = (
            'studio,item,units,price\nAsh,"Blue, bowl",7,18\nFir,Mug,3,12\n'
        )
        with self.launch("explorer.py:open_csv", files=files):
            self.expect("Sales CSV")
            self.send("\t\rchosen.csv\r")
            self.expect("Submit separately")
            self.send("yes\r")
            self.expect("Selected")
            self.send("\x1bOF\r")
            self.expect("Send the selected file")
            self.send("yes\r")
            self.expect("$162 sales")
            self.send("\x1bOF")
            self.expect("Find on page")
            self.expect("Blue, bowl")
            self.expect("126")
            self.assertFalse(Path(self.project, "selection.csv").exists())
            self.send("q")

    def test_postcard_adjacent_quote(self):
        shop = Path(__file__).resolve().parents[1] / "examples/postcards"
        files = {name: (shop / name).read_text() for name in ("file.py", "file.pyi")}
        with self.launch("file.py:quote", files=files):
            self.expect("Weight")
            self.expect("International")
            self.send("\t\r10\r\r\r")
            self.expect("45.0")
            self.send("q")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_postcard_proof_list_and_scrolled_result(self):
        source = Path(__file__).resolve().parents[1] / "examples/postcards/cards.py"
        with self.launch("cards.py:proof", files={"cards.py": source.read_text()}):
            self.expect("Colors")
            self.send("\t\r")
            self.expect("Add item")
            for index, color in enumerate(("red", "lime", "blue")):
                self.send("\t" * index + "\r" + color + "\r")
                self.expect(color)
            self.send("\t" * 4 + "\r")  # Use this list.
            self.expect("Reset Colors")
            self.send("\t\t\r")  # Skip Reset and run Proof.
            self.expect('"level": 29')
            self.expect('"level": 150')
            self.send("\x1bOF")  # End reveals the last swatch at 80 x 24.
            self.expect('"level": 76')
            self.send("q")

    def test_exact_decimal_text_and_default(self):
        source = Path(__file__).resolve().parents[1] / "examples/fidelity/amount.py"
        with self.launch("app.py:total", source.read_text()):
            self.expect("Amount")
            self.send("\t\r12345678901234567890.01\r\t\r")
            self.expect("12345678901234567890.03")
            self.send("q")

    def test_shipping_resize_in_editor_and_toggle(self):
        source = (
            "def calculate_shipping(weight: float, international: bool = False):\n"
            "    return weight * (4.5 if international else 1.25)\n"
        )
        with self.launch("calculate_shipping", source) as (process, slave):
            self.expect("Weight")
            self.send("\t\r1")
            self.expect("Clear")
            for size, label in [((6, 20), "Resize terminal"), ((16, 40), "Clear")]:
                termios.tcsetwinsize(slave, size)
                process.send_signal(signal.SIGWINCH)
                self.expect(label)
            self.send("0\r\r\r")
            self.expect("45.0")
            self.send("q")

    def test_shipping_nullable_default_and_explicit_values(self):
        source = (
            "from typing import Literal\n"
            "def quote_shipping(weight: float, international: bool = False,\n"
            "                   service: Literal['Standard', 'Express'] = 'Standard',\n"
            "                   note: str | None = None):\n"
            "    return f'{weight}/{international}/{service}/{note!r}'\n"
        )
        for keys, note in [
            ("\t\t\t\t", "None"),  # Leave Note untouched.
            ("\t\t\t\r\t\t", "None"),  # Set null, skip Reset.
            ("\t\t\r\r", "''"),  # Apply empty text.
            ("\t\t\rparcel\r", "'parcel'"),
        ]:
            with (
                self.subTest(note=note, keys=keys),
                self.launch("quote_shipping", source),
            ):
                self.expect("Weight")
                self.send("\t\r10\r" + keys + "\r")
                self.expect("10.0/False/Standard/" + note)
                self.send("q")

    def test_default_checked_and_explicit_unchecked(self):
        source = "def enabled(active: bool = True): return f'active={active}'\n"
        for keys, expected in [("\t\t", "True"), ("\t\r", "False")]:
            with self.subTest(expected=expected), self.launch("enabled", source):
                self.expect("Active")
                self.send(keys + "\r")
                self.expect("active=" + expected)
                self.send("q")

    def test_bare_project_and_named_form_keep_their_starting_screen(self):
        source = 'def welcome(person: str = "Reader") -> str: return person'
        for target in (None, ".", "app.py:welcome"):
            with self.subTest(target=target), self.launch(target, source):
                self.expect("Person   ‹ Reader ›")
                self.send("q")
        with self.launch(None):
            self.expect("Type to search")
            self.send("\x1b[21~")

    def test_launcher_back_reopens_the_same_module_and_preserves_the_draft(self):
        source = '''open("imported", "w")
def quote(weight: int):
    """Estimate postage."""
    open("called", "w")
    return weight
'''
        with self.launch("math.sqrt", source):
            self.expect("Run math.sqrt")
            self.send("\r81\r\x1b[15~\t\t\t\r")
            self.expect("Current project")
            self.send("\t\r")
            self.expect("Review app commands")
            self.send("\x1b")
            self.expect("Current project")
            self.send("\r")
            self.expect("Review app commands")
            self.send("\r")
            self.expect("Estimate postage.")
            self.expect("hug inspect app.py:quote --types")
            self.send("\x1b\x1b\x1b")
            self.expect("x  ‹ 81 ›")
            self.send("q")
            self.assertFalse((self.project / "imported").exists())
            self.assertFalse((self.project / "called").exists())

    def test_project_navigation_and_write(self):
        sample = Path(__file__).resolve().parents[1] / "examples/household_clock/app.py"
        for target in (".", "app.py"):
            with self.subTest(target=target), self.launch(target, sample.read_text()):
                self.expect("Household Clock")
                self.send("4")
                self.expect("Create Activity")
                self.send("\t\rPaint\r\t\rml\r\t\t\t\r")
                self.expect("Activity saved")
                self.send("1")
                self.expect("Household Clock")
                self.send("4\x1bOF")
                self.expect("Paint")
                self.send("q")

    def test_interrupt_in_modal_restores_terminal(self):
        # A non-interactive shell starts background jobs with SIGINT ignored.
        # Exec preserves that disposition. Model an interactive parent here.
        if signal.getsignal(signal.SIGINT) == signal.SIG_IGN:
            self.addCleanup(signal.signal, signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.default_int_handler)
        with self.launch("stdlib", status=130) as (process, slave):
            self.expect("Modules")
            self.assertFalse(termios.tcgetattr(slave)[3] & termios.ECHO)
            self.send("/")
            self.expect("Filter names")
            process.send_signal(signal.SIGINT)

    def test_short_object_hints_survive_a_long_docstring(self):
        with self.launch("stdlib") as (process, slave):
            self.expect("Type to search")
            termios.tcsetwinsize(slave, (12, 38))
            process.send_signal(signal.SIGWINCH)
            self.send("html.escape\r")
            self.expect("[w] Objects for reuse")
            self.send("w")
            # Curses can reuse the leading "[" already drawn for [w].
            self.expect("f] Edit inputs · [a] JSON arguments")
            self.send("f")
            self.expect("Edit a parameter")
            self.send("\x1bqq")

    def test_small_launcher_discards_only_the_form_after_confirmation(self):
        with self.launch("html.escape") as (process, slave):
            self.expect("Run html.escape")
            self.send("\rTea & Cake\rw")
            # During slow workspace startup the terminal listens for cancellation.
            # Submit only after the workspace has rendered its actions.
            self.expect("Operation history")
            self.send("r")
            self.expect("Type yes")
            self.send(" yes\r")
            self.expect("Tea &amp; Cake")
            self.send("\x1b")
            self.expect("F5 new call")
            termios.tcsetwinsize(slave, (12, 38))
            process.send_signal(signal.SIGWINCH)
            switch = "\x1b[15~\t\t\rhtml.unescape\r"
            self.send(switch)
            self.expect("Leave this form")
            self.expect("live objects")
            self.send("\x1b")
            self.expect("Tea & Cake")
            self.send(switch)
            self.expect("Type yes")
            self.send("yes\r")
            self.expect("reuse live results")
            self.send("wb\r")
            self.expect("result_1 · str")
            self.send("\x1bqq")

    def test_iterator_preview_and_deliberate_pages(self):
        with self.launch("itertools.count"):
            self.expect("Run itertools.count")
            self.send("o\t\r")
            self.expect("start  ‹")
            self.send("\r7\r\r3\rr")
            self.expect("This iterator preview cannot continue.")
            self.expect("[r] Run calls Python again.")
            self.expect("[w] Objects · Review current inputs.")
            self.expect("Run there to start fresh")
            self.expect("7,")
            self.send("w")
            self.expect("start=7, step=3")
            self.send("r")
            self.expect("Type yes")
            self.send(" yes\r")
            self.expect("Preview leaves the iterator in place.")
            self.send("c\x152\r")
            self.expect("Advance once by up to 2 items?")
            self.send("\x1b")
            self.expect("Take items")
            self.send("c\x152\r")
            self.expect("Advance once by up to 2 items?")
            self.send("yes\r")
            self.expect("{0: 7, 1: 10}")
            self.send("i\r")
            self.expect("[c] Take items")
            self.send("c\x153\r")
            self.expect("Advance once by up to 3 items?")
            self.send("yes\r")
            self.expect("{0: 13, 1: 16, 2: 19}")
            self.send("qq")

    def test_reuse_live_result_across_calls_and_review_on_a_small_screen(self):
        with self.launch("stdlib") as (process, slave):
            self.expect("Type to search")
            termios.tcsetwinsize(slave, (26, 42))
            process.send_signal(signal.SIGWINCH)
            self.send("html.escape\r")
            self.expect("[w] Objects")
            self.send("w")
            self.expect("[a] Arguments")
            self.send('a["Tea & Cake"]\rnmenu\rr')
            self.expect("Type yes")
            self.send(" yes\r")
            self.expect("Tea &amp; Cake")
            self.expect("Esc keeps objects")
            self.send("\x1b")
            self.expect("F5 new call")
            self.send("\x1b[15~\t\t\rhtml.unescape\r")
            self.expect("reuse live results")
            self.send("w")
            self.expect("b Bind")
            self.send("b\r\r")
            self.expect("s ← menu")
            self.send("r")
            self.expect("Type yes")
            self.send("\x1b")
            self.expect("Objects")
            self.send("r")
            self.expect("Type yes")
            self.send(" yes\r")
            self.expect("Tea & Cake")
            self.send("u\x15normalize\r")
            self.expect("Return after all steps")
            self.send("\r\r")
            self.expect("html.escape")
            self.send("\t\rtext\r\r")
            self.expect("Review function")
            termios.tcsetwinsize(slave, (12, 38))
            process.send_signal(signal.SIGWINCH)
            self.expect("PgUp/Dn  4/")
            self.send("\x1b[6~")
            self.expect("Recorded with Python")
            self.send("\x1bOF")
            self.expect("return result_2")
            self.send("\x1b")
            self.expect("Objects")
            self.assertFalse((self.project / "app.py").exists())
            self.send("qq")

    def test_guarded_function_cancel_and_save_earlier_steps(self):
        with self.launch("datetime.date") as (process, slave):
            self.expect("Run datetime.date")
            termios.tcsetwinsize(slave, (32, 100))
            process.send_signal(signal.SIGWINCH)
            self.send("w")
            # A slow workspace description accepts only Esc while loading.
            self.expect("f] Edit inputs · [a] JSON arguments")
            self.send("a[2024,2,29]\rr")
            self.expect("Type yes")
            self.send(" yes\r")
            self.expect("2024-02-29")
            self.send("gyear\r")
            self.expect("Read result_1.year once")
            self.send("yes\r")
            self.expect("result_2 · int")
            self.send("a\x15[2031,7,15]\rr")
            self.expect("Type yes")
            self.send(" yes\r")
            self.expect("2031-07-15")

            self.send("u")
            self.expect("first replay stop")
            self.expect("will be omitted")
            self.send("\x1b")
            self.expect("Objects")
            self.assertEqual(list(self.project.iterdir()), [])

            self.send("u")
            self.expect("first replay stop")
            self.send("yes\r")
            self.expect("Function name")
            self.send("\x15leap_day\r")
            self.expect("Return from earlier steps")
            self.expect("result_1")
            self.send("\r\r")
            self.expect("Name inputs or keep values fixed")
            self.send("\t\ryear\r\r")
            self.expect("Review function")
            self.expect("Only the earlier steps shown below will run.")
            self.expect("Omitted step 2")
            self.expect("all later steps (1)")
            self.send("\r")
            self.expect("New .py file")
            self.send("\x15leap.py\r")
            self.expect("Saved leap.py")
            source = (self.project / "leap.py").read_text()
            self.assertIn("datetime.date(year, 2, 29)", source)
            self.assertIn("return result_1", source)
            self.assertIn("replay stop before builtins.getattr", source)
            self.assertNotIn("getattr(", source)
            self.assertNotIn("2031", source)

            # Saving a partial function must leave the full history intact.
            self.send("efull.py\r")
            self.expect("Saved Python")
            script = (self.project / "full.py").read_text()
            self.assertIn("Stopped before builtins.getattr", script)
            self.assertIn("datetime.date(2031, 7, 15)", script)
            self.send("\x1bq")

    def test_live_dotted_search_repair_and_repeat(self):
        with self.launch("stdlib"):
            self.expect("Type to search")
            # Enter opens the best partial match without a filter dialog.
            self.send("math.sq\r")
            self.expect("Return the square root of x.")
            self.expect("Run imports this module")
            self.send("\r-1\rr")
            self.expect("Error")
            self.send("\x1bOH\t\r\x15144\rr")
            self.expect("12.0")
            self.send("\x1bOH\t\r\x1581\rr")
            self.expect("9.0")
            self.send("q")

    def test_list_letters_are_search_text_even_when_they_are_shortcuts(self):
        with self.launch("stdlib"):
            self.expect("Type to search")
            self.send("q")
            self.expect("queue")
            self.send("\x15json\r")
            self.expect("Module info")
            self.send("fkbhixq")
            self.expect("No matches")
            self.send("\x15loadz\x7fs\r")
            self.expect("json.loads")
            self.send("q")

    @unittest.skipUnless(importlib.util.find_spec("idna"), "needs installed idna")
    def test_remember_external_call_and_revoke(self):
        with self.launch("idna.encode"):
            self.expect("Run idna.encode")
            self.send("\rbücher.org\rr")
            self.expect("[x] Remember for this session")
            self.send(" yes\r")
            self.expect("xn--bcher-kva.org")
            self.send("r")
            self.expect("[x] Remember for this session")
            self.send("yes\r")
            self.expect("Approved for this session")
            self.send("\x1bOH\t\r\x15example.org\rr")
            self.expect("example.org")
            self.expect("Result")
            self.send("tr")
            self.expect("[x] Remember for this session")
            self.send("\x1bq")

    def test_package_and_read_only_declaration(self):
        with self.launch("stdlib"):
            self.expect("Modules")
            self.send("urllib\r")
            self.expect("urllib.parse")
            self.send("parse\r\x1bOQ")
            self.expect("parse.py")
            self.send("\r\x1b\x1b\x1b\x15os\rsystem\r")
            self.expect("Browse only")
            self.send("rq")

    def test_refuse_ambiguous_library_targets_before_import(self):
        marker = "from pathlib import Path\nPath('imported').touch()\n"
        month = marker + "def month(): return 'local'\n"
        clock = marker + "def time(): return 'local'\n"
        for target, files, diagnostic in [
            (
                "calendar.month",
                {"calendar.py": month},
                "Ambiguous library origin for calendar",
            ),
            ("time", {"a.py": clock, "b.py": clock}, "Check hug inspect time"),
        ]:
            with (
                self.subTest(target=target),
                self.launch(target, status=2, files=files) as (process, _),
            ):
                self.expect(diagnostic)
                process.wait(timeout=5)
                self.assertFalse((self.project / "imported").exists())
        with self.launch("calendar.py:month", files={"calendar.py": month}):
            self.expect("Month")
            self.send("\t\r")
            self.expect("local")
            self.send("q")

    def test_filter_help_and_escape_restore_parent(self):
        with self.launch("stdlib"):
            self.expect("Modules")
            self.expect("/ Filter")
            self.send("/math\r\r")
            self.expect("Module info")
            self.send("/log\r\r")
            self.expect("log(x:")
            self.expect("base  ‹ optional ›")
            self.send("\x1bOP")
            self.expect("Keyboard & mouse")
            self.expect("Esc or b   Back")
            self.expect("r   Run")
            self.expect("Ctrl+P   Find a control")
            self.send("\r")
            self.expect("math.log")
            self.send("\x1b")
            self.expect("Filter  [/]  log")
            self.send("\x1b")
            self.expect("Type to search")
            self.send("\x1b")
            self.expect("Python standard library")
            self.expect("Filter  [/]  math")
            self.send("\x1b[21~")

    def test_overload_shortcut_stays_available_on_a_read_only_variant(self):
        # The TypeGuard variant requires a callable, unlike fixed predicates.
        with self.launch("builtins.filter"):
            self.expect("Signature 1 of 4")
            self.send("o\t\r")
            self.expect("Browse only")
            self.send("o")
            self.expect("Change signature")
            self.send("\r")
            self.expect("Signature 1 of 4")
            self.send("q")

    def test_select_and_run_overload(self):
        with self.launch("itertools.repeat") as (process, slave):
            self.expect("Signature 1 of 2")
            self.send("\rdraft\ro")
            self.expect("Change signature")
            self.expect("times: int")
            termios.tcsetwinsize(slave, (16, 40))
            process.send_signal(signal.SIGWINCH)
            self.expect("times: int")
            self.send("\x1b")
            self.expect("‹ draft ›")
            self.send("o\t\r")
            self.expect("Signature 2 of 2")
            self.expect("object  ‹ required ›")
            self.expect("times  ‹ required ›  integer")
            self.send("\rhello\r\r2\rr")
            self.expect("Result")
            self.expect('"hello"')
            self.expect('"hello"')
            self.send("q")

    def test_calls(self):
        for target, fields, expected in [
            ("calendar.isleap", ["2024"], "True"),
            ("statistics.mean", ["[10,20,30]"], "20"),
            ("textwrap.fill", ["hello world", "5"], "world"),
            ("json.loads", ['{"count": 72}'], '"count": 72'),
            ("datetime.date", ["2024", "2", "29"], "2024-02-29"),
            ("datetime.date.isoformat", ["2024", "2", "29"], "2024-02-29"),
            ("collections.Counter", ['["a","a","b"]'], '"a": 2'),
            ("pathlib.PurePath", ['["book","pages"]'], "book/pages"),
            ("itertools.combinations", ['["first","last"]', "2"], '"last"'),
        ]:
            with self.subTest(target=target), self.launch(target):
                self.expect("Run ")
                for value in fields:
                    self.send("\r" + value + "\r")
                self.send("r")
                self.expect("Result")
                self.expect(expected)
                self.send("q")


if __name__ == "__main__":
    unittest.main()
