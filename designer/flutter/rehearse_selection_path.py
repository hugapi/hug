"""Select repeated placements and review the precise enclosing Run target."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_focus import review
from rehearse_layer_move import DESIGN, TITLE, focus
from rehearse_visual import MODULE, canvas, click, fixture


def trail(page):
    return page.get_by_role("button", name="Selection path")


def trial(page):
    canvas(page)
    click(page, TITLE + " heading")
    expect(button(page, "Run from block intro")).to_be_enabled()
    expect(trail(page)).to_contain_text(TITLE)
    focus(page, button(page, "Right here text"), reverse=True)
    page.keyboard.press("Alt+Shift+p")
    active = page.get_by_role("menuitem", name="1. Room column · east", exact=True)
    expect(active).to_be_visible()
    page.keyboard.press("Escape")
    expect(active).to_have_count(0)
    expect(button(page, "Run from block label")).to_be_enabled()
    focus(page, trail(page), reverse=True)
    page.keyboard.press("Enter")
    expect(active).to_be_visible()
    page.keyboard.press("Escape")
    expect(active).to_have_count(0)
    expect(button(page, "Run from block label")).to_be_enabled()
    page.keyboard.press("Enter")
    expect(active).to_be_visible()
    focus(page, active)
    page.keyboard.press("Enter")
    expect(button(page, "Run from block east")).to_be_enabled()
    review(page, {"kind": "block", "name": "east"})
    click(page, "Cancel")
    trail(page).click()
    page.get_by_role("menuitem", name=MODULE).click()
    expect(button(page, "Run from block east")).to_have_count(0)
    expect(button(page, "Review changes")).to_be_disabled()


def external_edits(page, root, source, original):
    python = root / MODULE
    layout = root / "hug.layout.toml"
    assert python.read_bytes() == source and layout.read_text() == original
    button(page, "Select Field title").first.dispatch_event("click")
    field = button(page, "Run from field export_activity.title")
    expect(field).to_be_enabled()
    renamed = source.replace(
        b"export_activity(title:", b"export_activity(caption:"
    ).replace(b"return title.upper()", b"return caption.upper()")
    python.write_bytes(renamed)
    click(page, "Refresh from disk")
    expect(button(page, "Select Field caption").first).to_be_attached()
    expect(field).to_have_count(0)
    expect(button(page, "Run from tool export_activity")).to_be_enabled()
    rebound = original.replace(
        "activities.py:export_activity", "activities.py:create_activity"
    )
    layout.write_text(rebound)
    click(page, "Refresh from disk")
    expect(trail(page)).to_have_count(0)
    expect(page.get_by_role("button", name="Run from ")).to_have_count(0)
    expect(button(page, "Review changes")).to_be_disabled()
    return renamed, rebound


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
        root = Path(temp)
        source = fixture(root)
        layout = root / "hug.layout.toml"
        original = DESIGN.replace("East", "Room").replace("West", "Room")
        original = original.replace(
            "blocks = [",
            'blocks = [\n {id="manual",kind="tool",target="activities.py:export_activity"},',
        )
        layout.write_text(original)
        browser = p.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [args.studio.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                trial(page)
                source, original = external_edits(page, root, source, original)
        finally:
            browser.close()
        assert set(root.iterdir()) == {root / MODULE, layout}
        assert (root / MODULE).read_bytes() == source and layout.read_text() == original
    print(
        "Verified exact breadcrumb selection, scoped review cancellation and stale destination removal after external edits."
    )
