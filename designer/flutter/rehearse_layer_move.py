"""Move a width-specific heading into a column inside tabs without changing Python."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_reuse import headings, save
from rehearse_visual import MODULE, canvas, click, fixture, safe

DESIGN = (Path(__file__).resolve().parent / "fixtures/layer_move.toml").read_text(
    encoding="utf-8"
)
TITLE = "Morning tasks"


def focus(page, target, *, reverse=False):
    for _ in range(85):
        if target.and_(page.locator(":focus")).count():
            return
        page.keyboard.press("Shift+Tab" if reverse else "Tab")
        page.evaluate(
            "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
        )
    raise AssertionError(f"Could not Tab to {target}")


def keyboard(page):
    focus(page, button(page, TITLE + " heading"))
    page.keyboard.press("Alt+ArrowUp")
    expect(button(page, "Move up")).to_be_disabled()
    page.keyboard.press("Alt+ArrowDown")
    expect(button(page, "Move up")).to_be_enabled()
    expect(button(page, "Review changes")).to_be_disabled()
    page.keyboard.press("Alt+Shift+m")
    destination = page.get_by_role("button", name="Destination Top level")
    expect(destination).to_be_attached()
    focus(page, destination)
    page.keyboard.press("Enter")
    expect(page.get_by_role("menuitem", name="1. Book / 1. East")).to_be_attached()
    expect(page.get_by_role("menuitem", name="1. Book", exact=True)).to_have_count(0)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(
        page.get_by_role("button", name="Destination 1. Book / 1. East")
    ).to_be_attached()
    focus(page, button(page, "Move here"))
    page.keyboard.press("Enter")


def drag(page):
    start = button(page, TITLE + " heading").bounding_box()
    end = button(page, "East column").bounding_box()
    x = start["x"] + 17
    y = start["y"] + start["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 34, y, steps=8)
    page.mouse.move(end["x"] + 65, end["y"] + end["height"] / 2, steps=24)
    page.mouse.up()


def trial(browser, root, studio, app, move):
    root.mkdir()
    python = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_text(DESIGN, encoding="utf-8")
    command = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        canvas(page)
        expect(button(page, "Select " + TITLE)).to_have_count(1)
        move(page)
        expect(button(page, "Review changes")).to_be_enabled()
        expect(button(page, "Move to top level")).to_be_attached()
        expect(button(page, "Move out one level")).to_have_count(0)
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()
        click(page, "Redo")
        expect(button(page, "Review changes")).to_be_enabled()
        assert layout.read_text() == DESIGN
        (book,) = save(page, layout)
        east, west = book["children"]
        assert west["id"] == "west"
        prior, moved = east["children"]
        assert prior["id"] == "label"
        assert moved == {
            "kind": "heading",
            "id": "intro",
            "text": TITLE,
            "variants": {"narrow": {"visible": False}},
        }
    data = layout.read_bytes()
    with visit(browser, root, command) as page:
        canvas(page)
        expect(button(page, "Select " + TITLE)).to_have_count(1)
        assert set(root.iterdir()) == {root / MODULE, layout}
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        for width, count in [(1280, 1), (390, 0), (1280, 1)]:
            page.set_viewport_size({"width": width, "height": 980})
            expect(button(page, "Create Activity")).to_be_enabled()
            headings(page, TITLE, count)
            assert "Right here" in safe(page)
    assert data == layout.read_bytes() and python == (root / MODULE).read_bytes()
    assert (root / "imported").exists() and not (root / "calls").exists()
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            by_pointer, by_key = [
                trial(
                    browser,
                    Path(temp) / move.__name__,
                    args.studio.resolve(),
                    args.app_launcher.resolve(),
                    move,
                )
                for move in (drag, keyboard)
            ]
            assert by_key == by_pointer
        finally:
            browser.close()
    print(
        "Verified equal keyboard and drag layouts, one move, undo and independent narrow visibility."
    )
