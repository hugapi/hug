"""Change from cards to a table and remove a field previously used as a subtitle."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, READER, canvas, click, exchange, fixture, pick, safe


def trial(root, browser, studio, app):
    code = fixture(root)
    layout = root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        canvas(page)
        click(page, "Exclude Export Activity")
        click(page, "Activities Result")
        click(page, "Cards")
        pick(page, "Title field", "title")
        pick(page, "Subtitle field", "author")
        expect(button(page, "Subtitle field author")).to_be_attached()
        click(page, "Table")
        click(page, "Hide author")
        expect(
            button(page, "Select Activities result").first.get_by_role(
                "row", name="Title Timestamp", exact=True
            )
        ).to_be_attached()
        click(page, "Review changes")
        expect(button(page, "Save changes")).to_be_enabled()
        assert not layout.exists()
        click(page, "Save changes")
        expect(button(page, "Review changes")).to_be_disabled()
        doc = tomllib.loads(layout.read_text())
        assert doc["visual"][MODULE]["results"][READER] == {
            "shared": {"kind": "table", "fields": ["title", "timestamp"]}
        }
    with visit(browser, root, command) as page:
        canvas(page)
        click(page, "Activities Result")
        expect(button(page, "Hide title")).to_be_enabled()
    assert (root / MODULE).read_bytes() == code and not (root / "imported").exists()
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        enter(page, "Title (required)", "Repair")
        enter(page, "Author (required)", "Fictional")
        with exchange(page, "action", "read") as read:
            click(page, "Create Activity")
        assert read.value.json()["rows"][0][1] == "Fictional"
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 900})
            expect(
                page.get_by_role("row", name="Title Timestamp", exact=True)
            ).to_be_attached()
            table = page.get_by_role("table").aria_snapshot()
            assert "Repair" in table and "Fictional" not in table
            safe(page)
    assert (root / "calls").read_text() == "saved\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            trial(
                Path(folder),
                browser,
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified former card subtitle hidden in both table widths. Reader data unchanged."
    )
