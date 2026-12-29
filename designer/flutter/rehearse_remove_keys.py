"""Remove an empty container by keyboard, undo and verify a clean draft."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_layer_move import focus
from rehearse_size_review import DESIGN
from rehearse_visual import MODULE, canvas, fixture


def trial(page):
    canvas(page)
    details = button(page, "Details column")
    focus(page, details)
    page.keyboard.press("Shift+F10")
    remove = page.get_by_role("menuitem", name="Remove container", exact=True)
    expect(remove).to_be_visible()
    focus(page, remove)
    page.keyboard.press("Enter")
    expect(details).to_have_count(0)
    expect(button(page, "Review changes")).to_be_enabled()
    page.keyboard.press("Control+z")
    expect(details).to_be_attached()
    expect(button(page, "Review changes")).to_be_disabled()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        root = Path(tmp)
        original = fixture(root)
        layout = root / "hug.layout.toml"
        layout.write_text(DESIGN)
        browser = p.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [args.launcher.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                trial(page)
        finally:
            browser.close()
        assert set(root.iterdir()) == {layout, root / MODULE}
        assert layout.read_text() == DESIGN and (root / MODULE).read_bytes() == original
    print("Verified Shift+F10 container removal and undo with no file changes.")
