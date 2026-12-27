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


def practice(browser, command, root):
    shutil.copy(HERE.parent / "examples/foundation/file.py", root)
    with session(browser, command, root, "file.py", 900) as (page, actions):
        click(page, "Activity (required)")
        page.get_by_role("menuitem", name="Read").dispatch_event("click")
        click(page, "Record")
        click(page, "Edit entry 1")
        corrected = page.get_by_role("textbox", name="Minutes (required)")
        expect(corrected).to_be_focused()
        expect(corrected).to_have_value("10")
        type_in(page, "Minutes (required)", "0")
        click(page, "Correct")
        expect(page.get_by_text("Check your submission.", exact=False)).to_be_attached()
        expect(corrected).to_have_value("0")
        type_in(page, "Minutes (required)", "15")
        click(page, "Correct")
        expect(
            page.get_by_role(
                "group",
                name=re.compile(
                    r"Recent Entry 1 Revision 2 Time .* Activity Read Minutes 15"
                ),
            )
        ).to_be_attached()
        assert actions == [
            "open",
            "read",
            "record",
            "read",
            "correct",
            "correct",
            "read",
        ], actions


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
        click(page, "Edit entry 1")
        quantity = page.get_by_role("textbox", name="New Quantity")
        expect(quantity).to_be_focused()
        expect(quantity).to_have_value("3")
        expect(page.get_by_role("textbox", name="Entry")).to_have_count(0)
        expect(page.get_by_role("textbox", name="Revision")).to_have_count(0)
        type_in(page, "New Quantity", "4")
        updated = re.compile(
            r"Recent Entry 1 Revision 2 Local Time .* Task Sand Quantity 4 Note Birch$"
        )
        with session(browser, command, root, "file.py", 360) as (peer, other):
            click(peer, "Edit entry 1")
            type_in(peer, "New Quantity", "5")
            assert other == ["open", "read"], other
            page.keyboard.press("Tab")
            helpers["frames"](page)
            page.keyboard.press("Enter")
            expect(recent).to_have_accessible_name(updated)
            click(peer, "Refresh")
            expect(peer.get_by_role("group", name=updated)).to_be_attached()
            click(peer, "Correct quantity")
            expect(peer.get_by_text("Refresh Recent", exact=False)).to_be_attached()
            stale = peer.get_by_role("textbox", name="New Quantity")
            stale.dispatch_event("click")
            expect(stale).to_be_focused()
            expect(stale).to_have_value("5")
            assert other == ["open", "read", "read", "correct"], other
        draft = page.get_by_role("textbox", name="Note")
        draft.dispatch_event("click")
        expect(draft).to_be_focused()
        expect(draft).to_have_value("Draft")
        assert actions == ["open", "read", "record", "read", "correct", "read"], actions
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
        practice(browser, command, root)
        journal(browser, command, root)
    print(
        "Flutter journals passed at 900, 390 and 360 px, including restart and stale correction."
    )
