"""Carry a blank visual sketch into ordinary Python, then run it independently."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, safe

TITLE = "Repair night"
DETAIL = "Bring a lamp."


def approve(page):
    expect(button(page, "Save changes")).to_be_disabled()
    page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
    click(page, "Save changes")


def design(root, browser, studio):
    path = root / "app.py"
    command = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1480, "height": 1120})
        click(page, "Blank canvas")
        click(page, "Add heading")
        enter(page, "Heading text", TITLE)
        click(page, "Insert content")
        click(page, "Paragraph")
        enter(page, "Paragraph", DETAIL)
        expect(button(page, "Select " + DETAIL)).to_have_count(2)
        assert not list(root.iterdir())
        click(page, "Create page from sketch")
        with exchange(page, "op", "create") as first:
            click(page, "Review Python")
        intent = first.value.request.post_data_json["intent"]
        assert intent["root"] == {
            "kind": "column",
            "children": [
                {"kind": "heading", "text": TITLE, "level": 1},
                {"kind": "text", "text": DETAIL},
            ],
        }, intent
        diff = first.value.json()["result"]["diff"]
        assert TITLE in diff and DETAIL in diff and "@hug.page" in diff
        click(page, "Back")
        assert not list(root.iterdir())
        click(page, "Review Python")
        approve(page)
        expect(button(page, "Open page home · app.py")).to_be_enabled()
        saved = path.read_bytes()
        assert {path} == set(root.iterdir())
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        assert not list(root.iterdir())
        click(page, "Redo")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        assert path.read_bytes() == saved
    with visit(browser, root, command) as page:
        expect(button(page, "Open page home · app.py")).to_be_enabled()
        assert {path} == set(root.iterdir())
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        root = Path(temp)
        browser = pw.chromium.launch()
        try:
            saved = design(root, browser, args.studio.resolve())
            with visit(
                browser,
                root,
                [args.app_launcher.resolve(), "hug", "web", "--no-open", "app.py"],
            ) as page:
                expect(page.get_by_text(TITLE, exact=True)).to_be_attached()
                assert DETAIL in safe(page)
            assert (root / "app.py").read_bytes() == saved
        finally:
            browser.close()
    print(
        "Verified a blank sketch, Python review, cancellation, creation, undo, redo, reopen and independent run."
    )


if __name__ == "__main__":
    main()
