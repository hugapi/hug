"""Exercise exact input refusal and local preview in the installed web client."""

import argparse
import re
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from test_browser import click, session, type_in


def exercise(page, actions):
    expect(page.get_by_role("button", name="Objects", exact=True)).to_be_enabled(
        timeout=20000
    )
    click(page, "Objects")
    expect(page.get_by_role("heading", name="Objects", exact=True)).to_be_attached()
    expect(page.get_by_role("button", name="Back", exact=True)).to_be_attached()
    expect(page.get_by_role("button", name="Review and run", exact=True)).to_be_enabled(
        timeout=15000
    )
    type_in(page, re.compile("^Module and callable"), "math.isqrt")
    click(page, "Load inputs")
    field = re.compile(r"^n\b")
    type_in(page, field, "81")
    click(page, "Review and run")
    click(page, "Approve for session")
    expect(page.get_by_role("group", name="9", exact=True)).to_be_attached()

    approved = "Run · Approved for session"
    before = list(actions)
    type_in(page, field, "9007199254740993")
    click(page, approved)
    # The persistent warning is static text. Ignore the transient live copy.
    warning = (
        "This browser cannot preserve integers beyond ±9007199254740991. "
        "Use hug tui for this call."
    )
    expect(page.locator("body")).to_match_aria_snapshot(f"- text: {warning}")
    if actions != before:
        raise RuntimeError("An unrepresentable browser integer reached the host")

    type_in(page, field, "144")
    click(page, approved)
    expect(page.get_by_role("group", name="12", exact=True)).to_be_attached()
    before = list(actions)
    click(page, "View preview data")
    dialog = page.get_by_role("alertdialog")
    expect(
        dialog.get_by_role("group", name=re.compile(r'"text": "12"'))
    ).to_be_attached()
    click(page, "Close")
    expect(dialog).to_have_count(0)
    if actions != before:
        raise RuntimeError("Inspecting the preview requested more object data")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path)
    command = [parser.parse_args().hug.resolve(), "web"]
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        session(browser, command, folder, "math.sqrt", 1280) as args,
    ):
        exercise(*args)
    print("Verified session approval, integer refusal, correction and local preview.")
