"""Author a correction link, then exercise it in two standalone Flutter sessions.

The wrappers accept hug plus CLI arguments, as in rehearse.py. Each launch uses
a private copy of workshop_team with fresh local credentials and an empty store.
"""

import argparse
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick

MODULE = "app.py"
NOTE = "Ready to sand"
MAPPING = {
    "form": "change",
    "identity": "entry",
    "revision": "revision",
    "fields": {"status": "status", "note": "note"},
}


def design(browser, launcher, root):
    original = (HERE.parents[1] / "examples/workshop_team" / MODULE).read_bytes()
    start = original.index(b"            edit=change.from_row(")
    end = original.index(b"\n", original.index(b"            ),", start)) + 1
    module = root / MODULE
    before = original[:start] + original[end:]
    module.write_bytes(before)

    def unchanged():
        assert set(root.iterdir()) == {module}
        assert module.read_bytes() == before

    command = [launcher, "hug", "design", "--web", "--no-open", "app.py:workshop"]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 2000})
        click(page, "Row editing")
        pick(page, "Correction form", "change · revise")
        pick(page, "Identity input", "entry")
        pick(page, "Revision input", "revision")
        for field, column in MAPPING["fields"].items():
            pick(page, f"Column for {field}", column)
        click(page, "Review Python")
        expect(button(page, "Save changes")).to_be_disabled()
        click(page, "Back")
        unchanged()
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        payload = review.value.request.post_data_json
        assert payload["operation"] == {
            "kind": "set_row_edit",
            "path": [4],
            "edit": MAPPING,
        }
        result = review.value.json()["result"]
        assert result["actor"]["name"] == "identify"
        assert "change.from_row(" in result["diff"]
        unchanged()
        page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
        with exchange(page, "op", "manage") as save:
            click(page, "Save changes")
        assert save.value.request.post_data_json == {
            **payload,
            "mode": "save",
            "acknowledged": True,
            "digest": result["digest"],
        }
        expect(button(page, "Undo")).to_be_enabled()
        saved = module.read_bytes()
        expect(button(page, "Show table recent · 0.4")).to_have_count(2)
        expect(button(page, "Show form change · 0.5")).to_have_count(1)
        click(page, "Show form begin · 0.3.1")
        expect(
            page.get_by_role("heading", name="form begin · 0.3.1")
        ).to_be_in_viewport()
        button(page, "Show table recent · 0.4").first.dispatch_event("click")
        expect(
            page.get_by_role("heading", name="table recent · 0.4")
        ).to_be_in_viewport()
        click(page, "Show form change · 0.5")
        expect(
            page.get_by_role("heading", name="form change · 0.5")
        ).to_be_in_viewport()
        click(page, "Data and sync")
        expect(
            page.get_by_text("declares an identity provider", exact=False).first
        ).to_be_attached()
        tree = page.get_by_role("alertdialog").aria_snapshot()
        for method in (
            "recent → .get_many",
            "recent → .snapshots",
            "revise → .update",
            "revise → .get",
        ):
            assert method in tree, tree
        assert "workshop.sqlite3" not in tree
        assert module.read_bytes() == saved and set(root.iterdir()) == {module}
        assert b"edit=change.from_row(" in saved
        assert b"refresh_on=(begin.success, change.success)" in saved
        assert b'provide={"_actor": identify}' in saved
    return saved


def sign_in(page, code):
    page.set_viewport_size({"width": 1450, "height": 2000})
    entry = page.get_by_role("textbox", name="Authorization")
    entry.click()
    expect(entry).to_be_focused()
    page.keyboard.type(code, delay=28)
    click(page, "Sign in")
    expect(button(page, "Sign out")).to_be_enabled()


def select(page):
    edit = page.get_by_role("button", name=re.compile(r"^Edit entry \d+$"))
    expect(edit).to_be_enabled()
    requests = []

    def record(request):
        if request.method == "POST":
            requests.append(request.method)

    page.on("request", record)
    try:
        edit.dispatch_event("click")
        expect(button(page, "Status (required) Running")).to_be_enabled()
        note = page.get_by_role("textbox", name="Note (required)", exact=True)
        note.click()
        expect(note).to_have_value("Started at the bench")
        assert not requests
    finally:
        page.remove_listener("request", record)


def exercise(browser, launcher, root):
    command = [launcher, "hug", "web", "--flutter", "--no-open", "--sign-in", MODULE]
    kim, jo = secrets.token_hex(24), secrets.token_hex(24)
    final = re.compile(
        r"Recent Entry \d+ Revision 2 Project Cabinet Task Cut Status Done .*Started By Kim Edited By Jo Note "
        + NOTE
    )
    with patch.dict(os.environ, WORKSHOP_KIM=kim, WORKSHOP_JO=jo):
        with visit(browser, root, command) as first:
            sign_in(first, kim)
            enter(first, "Title (required)", "Cabinet")
            click(first, "Create Project")
            expect(
                first.get_by_text("Project ready. Choose it below.").first
            ).to_be_attached()
            click(first, "Choose Project")
            click(first, "Cabinet · ID 1")
            expect(button(first, "Start session")).to_be_enabled()
            pick(first, "Task (required)", "Cut")
            enter(first, "Note", "Started at the bench")
            click(first, "Start session")
            select(first)
            with visit(browser, root, command) as second:
                sign_in(second, jo)
                select(second)
                pick(second, "Status (required)", "Done")
                enter(second, "Note (required)", " ")
                click(second, "Save changes")
                expect(
                    second.get_by_text("Leave a handoff note before finishing.").first
                ).to_be_attached()
                assert "Revision 2" not in second.locator("body").aria_snapshot()
                enter(second, "Note (required)", NOTE)
                click(second, "Save changes")
                expect(second.get_by_role("group", name=final)).to_have_count(1)
            # This draft still carries revision 1. It cannot replace Jo's work.
            pick(first, "Status (required)", "Done")
            enter(first, "Note (required)", "Stale draft")
            click(first, "Save changes")
            expect(
                first.get_by_text("Refresh Recent and review the latest entry.").first
            ).to_be_attached()
            draft = first.get_by_role("textbox", name="Note (required)")
            draft.click()
            expect(draft).to_have_value("Stale draft")
        with visit(browser, root, command) as reopened:
            sign_in(reopened, kim)
            expect(reopened.get_by_role("group", name=final)).to_have_count(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        browser = playwright.chromium.launch()
        try:
            saved = design(browser, args.launcher.resolve(), root)
            exercise(browser, args.app_launcher.resolve(), root)
            assert (root / MODULE).read_bytes() == saved
        finally:
            browser.close()


if __name__ == "__main__":
    main()
