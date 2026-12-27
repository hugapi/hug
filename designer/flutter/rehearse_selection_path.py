"""Select repeated placements and review the precise enclosing Run target."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_focus import review
from rehearse_layer_move import DESIGN, TITLE
from rehearse_visual import MODULE, canvas, click, fixture


def trail(page):
    return page.get_by_role("button", name="Selection path")


def trial(page):
    canvas(page)
    click(page, TITLE + " heading")
    expect(button(page, "Run from block intro")).to_be_enabled()
    expect(trail(page)).to_contain_text(TITLE)
    click(page, "Right here text")
    trail(page).click()
    expect(page.get_by_role("menuitem").first).to_be_visible(timeout=2500)
    page.get_by_role("menuitem", name="1. Room column · east", exact=True).click()
    expect(button(page, "Run from block east")).to_be_enabled()
    review(page, {"kind": "block", "name": "east"})
    click(page, "Cancel")
    trail(page).click()
    page.get_by_role("menuitem", name=MODULE).click()
    expect(button(page, "Run from block east")).to_have_count(0)
    expect(button(page, "Review changes")).to_be_disabled()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
        root = Path(temp)
        source = fixture(root)
        layout = root / "hug.layout.toml"
        original = DESIGN.replace("East", "Room").replace("West", "Room")
        layout.write_text(original)
        browser = p.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [args.studio.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                trial(page)
        finally:
            browser.close()
        assert set(root.iterdir()) == {root / MODULE, layout}
        assert (root / MODULE).read_bytes() == source and layout.read_text() == original
    print(
        "Verified exact breadcrumb selection, scoped review cancellation and unchanged source."
    )
