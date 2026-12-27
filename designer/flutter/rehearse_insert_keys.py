"""Open the installed editor's Insert content menu using only keys."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_layer_move import focus
from rehearse_visual import MODULE, canvas, exchange, fixture


def insert(page):
    canvas(page)
    anchor = button(page, "Insert content")
    focus(page, anchor)
    page.keyboard.press("Enter")
    item = button(page, "Heading")
    expect(item).to_be_attached()
    page.keyboard.press("Escape")
    expect(item).to_have_count(0)
    expect(button(page, "Review changes")).to_be_disabled()
    page.keyboard.press("Enter")
    expect(item).to_be_attached()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(button(page, "Review changes")).to_be_enabled()
    expect(page.get_by_role("textbox", name="Paragraph", exact=True)).to_be_attached()
    with exchange(page, "op", "adaptive_layout") as reviewed:
        page.keyboard.press("Control+s")
    proposal = reviewed.value.request.post_data_json
    assert "digest" not in proposal
    (block,) = proposal["visual"]["blocks"]
    assert block["kind"] == "text"
    expect(button(page, "Save changes")).to_be_enabled()
    page.keyboard.press("Escape")
    expect(button(page, "Save changes")).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(button(page, "Review changes")).to_be_disabled()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
        root = Path(temp)
        source = fixture(root)
        browser = p.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [args.studio.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                insert(page)
        finally:
            browser.close()
        assert (
            set(root.iterdir()) == {root / MODULE}
            and (root / MODULE).read_bytes() == source
        )
    print(
        "Verified Tab to Insert content, cancel, reopen, choose Paragraph, review and undo without a pointer."
    )
