"""Verify the workshop on the paired Flutter web client and across restarts."""

import argparse
import re
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "test_browser.py"))
session, click, type_in = (helpers[name] for name in ("session", "click", "type_in"))


def journal(browser, command, root):
    for name in ("file.py", "review.py"):
        shutil.copy(HERE.parent / "examples/workshop/journal" / name, root)
    with session(browser, command, root, "file.py", 390) as (page, actions):
        expect(
            page.get_by_role("group", name="Recent No entries yet.")
        ).to_be_attached()
        click(page, "Task (required)")
        page.get_by_role("menuitem", name="Sand").dispatch_event("click")
        type_in(page, re.compile("^Quantity$"), "3")
        type_in(page, "Note", "Birch")
        type_in(page, "Minutes Ago", "15")
        click(page, "Record activity")
        recent = page.get_by_role("group", name=re.compile("^Recent "))
        expect(recent).to_have_accessible_name(
            re.compile(
                r"Recent Entry 1 Revision 1 Local Time .* Task Sand Quantity 3 Note Birch$"
            )
        )
        # Flutter attaches the live value when the editable node takes focus.
        minutes = page.get_by_role("textbox", name="Minutes Ago")
        minutes.dispatch_event("click")
        expect(minutes).to_be_focused()
        expect(minutes).to_have_value("0")
        type_in(page, "Note", "Draft")
        for name, value in (("Entry", "1"), ("Revision", "1"), ("New Quantity", "4")):
            type_in(page, name, value)
        page.keyboard.press("Tab")
        helpers["frames"](page)
        page.keyboard.press("Enter")
        updated = re.compile(
            r"Recent Entry 1 Revision 2 Local Time .* Task Sand Quantity 4 Note Birch$"
        )
        expect(recent).to_have_accessible_name(updated)
        draft = page.get_by_role("textbox", name="Note")
        draft.dispatch_event("click")
        expect(draft).to_be_focused()
        expect(draft).to_have_value("Draft")
        type_in(page, "New Quantity", "5")
        page.keyboard.press("Tab")
        helpers["frames"](page)
        page.keyboard.press("Enter")
        expect(page.get_by_text("Refresh Recent", exact=False)).to_be_attached()
        expect(recent).to_have_accessible_name(updated)
        assert actions == [
            "open",
            "read",
            "record",
            "read",
            "correct",
            "read",
            "correct",
        ], actions
    with session(browser, command, root, "file.py", 360) as (page, actions):
        expect(page.get_by_role("group", name=updated)).to_be_attached()
        assert actions == ["open", "read"], actions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path)
    launcher = parser.parse_args().launcher
    command = (
        [launcher.resolve(), "hug", "web", "--flutter"]
        if launcher
        else [sys.executable, "-IB", HERE / "runtime.py", "--web"]
    )
    with (
        tempfile.TemporaryDirectory() as root,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        journal(browser, command, root)
    print(
        "Flutter journal passed at 390 and 360 px, including restart and stale correction."
    )
