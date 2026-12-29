"""Check transferred drafts in the installed web client with Pillow available."""

import argparse
import re
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from test_browser import click, frames, session, type_in


def exercise(page):
    def box(name):
        return page.get_by_role("textbox", name=name, exact=True)

    expect(box("mode")).to_be_attached(timeout=20000)
    type_in(page, re.compile("^mode$"), "RGB")
    type_in(page, re.compile("^size$"), "[640, 480]")
    click(page, "More options (1)")
    type_in(page, re.compile("^color$"), "blue")
    click(page, "Open inputs in Objects")
    expect(page.get_by_role("button", name="Review and run")).to_be_enabled()
    hint = "Contains text. Focus to read or edit."
    values = {
        "Module and callable": "PIL.Image.new",
        "mode": "RGB",
        "size": "[640, 480]",
        "color": "blue",
    }

    def check_draft():
        for name in values:
            expect(box(name)).to_have_accessible_description(hint)
            expect(box(name)).not_to_be_focused()
        expect(box("Result name (optional)")).to_have_accessible_description("")

    check_draft()
    click(page, "Review and run")
    dialog = page.get_by_role("alertdialog")
    expect(
        dialog.get_by_role("group", name=re.compile(r'\["RGB",\[640,480\],"blue"\]'))
    ).to_be_attached()
    click(page, "Cancel")
    expect(dialog).to_have_count(0)
    check_draft()
    raw = page.get_by_role("switch", name=re.compile("^Raw JSON"))
    raw.dispatch_event("click")
    for name in ("mode", "size", "color"):
        expect(box(name)).to_have_count(0)
    expect(page.locator(f'[aria-description="{hint}"]')).to_have_count(1)
    raw.dispatch_event("click")
    check_draft()
    for name, value in values.items():
        field = box(name)
        field.dispatch_event("click")
        expect(field).to_be_focused()
        expect(field).to_have_value(value)
        expect(field).to_have_accessible_description("")

    # A change of hint must not recreate the browser input on blur.
    for name, value in values.items():
        expect(box(name)).to_have_value(value)

    box("color").dispatch_event("click")
    expect(box("color")).to_be_focused()
    frames(page)
    page.keyboard.press("Control+a")
    page.keyboard.press("Backspace")
    expect(box("color")).to_have_value("")
    page.keyboard.press("Tab")
    expect(box("color")).not_to_be_focused()
    expect(box("color")).to_have_accessible_description("")
    click(page, "Manage session")
    page.get_by_role("menuitem", name="Reset workspace").dispatch_event("click")
    click(page, "Reset workspace")
    expect(box("mode")).to_have_count(0)
    expect(box("Module and callable")).to_have_accessible_description("")
    frames(page)
    if page.locator("input,textarea").evaluate_all("nodes => nodes.some(n => n.value)"):
        raise AssertionError("Reset retained an input value")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path)
    command = [parser.parse_args().hug.resolve(), "web"]
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        session(browser, command, folder, "PIL.Image.new", 1280) as (page, _),
    ):
        exercise(page)
    print("Verified draft hints, focus, untouched review, clearing and reset.")
