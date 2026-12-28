"""Opt-in Linux rehearsal using the setup in docs/shipping-journey.md.

Install the same core wheel alone in a second environment and run
CORE_HUG=/path/to/core/bin/hug python -IB tests/shipping_journey/persistence.py
with the graphical environment's Python. Each test uses fresh example copies.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HUG = Path(sys.executable).with_name("hug")
sys.path.insert(0, str(ROOT / "flutter"))


def native(hug, target):
    # Run in system Python for GI. Isolate before importing AT-SPI.
    from native_smoke import controls, isolate, running, wait

    project = Path.cwd()
    with tempfile.TemporaryDirectory() as scratch, ExitStack() as stack:
        isolate(scratch, stack)
        os.chdir(project)
        os.environ["HUG_PYTHON"] = str(hug.with_name("python"))
        stack.enter_context(running(hug, "ui", target))
        nodes, find, tap, _, value, enter = controls("org.hugapi.hug_flutter")
        if target == "file.py":
            first = "Activity\nSketch\nMinutes\n10\nNote\nTerminalDraft"
            wait(lambda: find("panel", first), "Terminal record on desktop")
            tap("button", "Activity")
            tap("button", "Read")
            wait(lambda: find("button", "Activity (required)\nRead"), "Select Read")
            wait(lambda: value("Minutes") == "10", "Default minutes")
            enter("Note", "NativeDraft")
            tap("button", "Record")
            wait(lambda: find("panel", "Saved entry 2."), "Desktop save")
            wait(lambda: find("panel", "Note\nNativeDraft"), "Desktop record")
        else:
            tap("button", "Source")
            tap("button", "semicolon")
            tap("button", "Target")
            tap("button", "comma")
            wait(lambda: find("button", "Target\ncomma"), "Select comma")
            enter("Text", "001;Oak")
            tap("button", "Convert CSV")
            from gi.repository import Atspi

            # Unwrapped results are selectable text, separate from the label.
            wait(
                lambda: any(
                    node.get_role_name() == "text"
                    and Atspi.Text.get_text(node, 0, -1) == "001,Oak"
                    for node in nodes()
                ),
                "Desktop CSV output",
            )


class Persistence(unittest.TestCase):
    def example(self, name, *files):
        project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for file in ("file.py", *files):
            shutil.copyfile(ROOT / "examples" / name / file, project / file)
        return project

    def desktop(self, project, target):
        subprocess.run(
            ["/usr/bin/python3", "-IB", __file__, "--native", HUG, target],
            cwd=project,
            timeout=60,
            check=True,
        )

    def browser(self, project, target):
        from playwright.sync_api import sync_playwright
        from test_browser import session

        driver = self.enterContext(sync_playwright())
        browser = self.enterContext(
            driver.chromium.launch(executable_path=os.environ.get("CHROME"))
        )
        return self.enterContext(session(browser, [HUG, "web"], project, target, 1280))

    def test_shared_journal(self):
        import pexpect
        from playwright.sync_api import expect

        project = self.example("foundation")
        core = Path(os.environ["CORE_HUG"]).absolute()
        with pexpect.spawn(
            str(core),
            ["tui", "file.py"],
            cwd=str(project),
            env={
                "HOME": str(project),
                "HUG_PYTHON": str(core.with_name("python")),
                "TERM": "xterm-256color",
                "LC_ALL": "C.UTF-8",
            },
            dimensions=(24, 80),
            encoding="utf8",
            timeout=8,
        ) as tty:
            tty.expect_exact("Practice journal")
            # Choose Sketch, skip Reset and Minutes, enter Note and submit.
            tty.send("\t\r\r\t\t\t\rTerminalDraft\r\r")
            tty.expect_exact("Saved entry 1.")
            self.desktop(project, "file.py")
            # F5 refreshes the existing session. Find the new row with Ctrl+P.
            tty.send("\x1b[15~\x10Edit\r")
            tty.expect_exact("Edit · 2")
            tty.send("\r\r")
            tty.expect_exact("Entry  2 · fixed")
            tty.expect_exact("Revision  1 · fixed")
            tty.send("\t\t\r\x1517\r\r")
            tty.expect_exact("Save changes to the selected row?")
            tty.send("yes\r")
            tty.expect_exact("Completed · Correct")
            tty.send("q")
            tty.expect(pexpect.EOF)
        self.assertEqual(tty.exitstatus, 0)

        page, actions = self.browser(project, "file.py")
        expect(page.get_by_role("group", name="Recent")).to_have_accessible_name(
            re.compile(
                r"^Recent Entry 2 Revision 2 Time \S+ \d+ \d+:\d+ Activity Read Minutes 17 Note NativeDraft "
                r"Entry 1 Revision 1 Time \S+ \d+ \d+:\d+ Activity Sketch Minutes 10 Note TerminalDraft$"
            )
        )
        self.assertEqual(actions, ["open", "read"])

    def test_csv(self):
        from playwright.sync_api import expect
        from test_browser import click, type_in

        project = self.example("csv_tool", "file.hug.toml", "report.py")
        self.desktop(project, "convert_csv")
        page, actions = self.browser(project, "convert_csv")
        type_in(page, "Text", "001;Oak")
        click(page, "Source comma")
        page.get_by_role("menuitem", name="semicolon").dispatch_event("click")
        click(page, "Target tab")
        page.get_by_role("menuitem", name="comma").dispatch_event("click")
        click(page, "Convert CSV")
        result = page.get_by_role("group", name="Converted rows").get_by_role("textbox")
        # Flutter populates the disabled selectable text field on a pointer tap.
        result.click(force=True)
        expect(result).to_have_value("001,Oak")
        self.assertEqual(actions, ["open", "convert_csv"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--native"]:
        native(Path(sys.argv[2]), sys.argv[3])
    else:
        os.environ["HUG_PYTHON"] = sys.executable
        unittest.main(verbosity=2)
