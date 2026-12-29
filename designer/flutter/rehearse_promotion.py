"""Carry a blank visual sketch into ordinary Python, then run it independently."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, canvas, click, exchange, fixture, safe

TITLE = "Repair night"
DETAIL = "Bring a lamp."


def approve(page):
    expect(button(page, "Save changes")).to_be_disabled()
    page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
    # The checkbox event can arrive before Flutter updates button semantics.
    expect(button(page, "Save changes")).to_be_enabled()
    click(page, "Save changes")


def design(root, browser, studio, *, linked=False):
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
        if linked:
            click(page, "Add linked page")
            enter(page, "Destination title", "Repairs")
            moved = page.get_by_role("checkbox", name="Item 2 · text")
            moved.dispatch_event("click")
            expect(moved).to_be_checked()
            click(page, "Add linked page")
            enter(page, "Destination title", "Hours")
            enter(page, "Destination route", "/times")
            enter(page, "Page text", "Fridays at six")
            click(page, "Move earlier")
            click(page, "Remove destination")
            click(page, "Keep page")
            assert not list(root.iterdir())
        with exchange(page, "op", "create") as first:
            click(page, "Review Python")
        intent = first.value.request.post_data_json["intent"]
        assert intent["root"] == {
            "kind": "column",
            "children": [
                {"kind": "heading", "text": TITLE, "level": 1},
                *([] if linked else [{"kind": "text", "text": DETAIL}]),
            ],
        }, intent
        diff = first.value.json()["result"]["diff"]
        if linked:
            assert len(first.value.json()["result"]["pages"]) == 3
            assert first.value.request.post_data_json["siblings"][1]["root"][
                "children"
            ][-1] == {"kind": "text", "text": DETAIL}
            assert diff.count(DETAIL) == 1
            assert first.value.request.post_data_json["navigation"] == [
                ["Home", "/"],
                ["Hours", "/times"],
                ["Repairs", "/repairs"],
            ]
            assert diff.count("@hug.page") == 3 and "hug.site(" in diff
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
        if linked:
            button(page, "Open page home · app.py").click()
            expect(page.get_by_role("menu", name="Popup menu")).to_be_attached()
            page.get_by_role(
                "menuitem", name="show_repairs · app.py", exact=True
            ).dispatch_event("click")
            expect(button(page, "Open page show_repairs · app.py")).to_be_enabled()
            assert "Bring a lamp." in safe(page)
    return saved


def saved_group(root, browser, studio, runtime):
    root.mkdir()
    source = fixture(root)
    path = root / "app.py"
    layout = root / "hug.layout.toml"
    settings = b"""# Keep a hand-written comment.
[visual."activities.py"]
version = 1
blocks = [
  { kind = "column", id = "info", children = [
    { kind = "heading", id = "intro", text = "Repair night" },
    { kind = "text", id = "detail", text = "Bring a lamp." },
  ] },
  { kind = "text", id = "other", text = "Separate content" },
]
"""
    layout.write_bytes(settings)
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, editor) as page:
        canvas(page)
        click(page, "column")
        click(page, "Copy group to page")
        click(page, "Cancel")
        assert not path.exists()
        click(page, "Copy group to page")
        click(page, "Set up page")
        with exchange(page, "op", "create") as first:
            click(page, "Review Python")
        diff = first.value.json()["result"]["diff"]
        assert TITLE in diff and DETAIL in diff and "@hug.page" in diff
        assert "Separate content" not in diff and "create_activity" not in diff
        assert not path.exists()
        approve(page)
        expect(button(page, "Open page home · app.py")).to_be_enabled()
    assert layout.read_bytes() == settings
    assert (root / MODULE).read_bytes() == source
    assert set(root.iterdir()) == {path, layout, root / MODULE}
    with visit(browser, root, [runtime, "hug", "web", "--no-open", "app.py"]) as page:
        expect(page.get_by_text(TITLE, exact=True)).to_be_attached()
        assert DETAIL in safe(page) and "Separate content" not in safe(page)
    assert not (root / "imported").exists()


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
            saved_group(
                root / "copy",
                browser,
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified a blank sketch, Python review, cancellation, creation, undo, redo, reopen and independent run."
    )


if __name__ == "__main__":
    main()
