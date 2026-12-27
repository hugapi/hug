"""Review a local page search in studio, then use it without studio installed."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, READER, click, exchange, fixture, safe

BASE = b"""# Workshop
[modules."activities.py"]
layout = "stack"
hidden = ["activities.py:export_activity"]

[visual."activities.py"]
version = 1
results = {"activities.py:activities" = {shared = {kind = "table", fields = ["title", "timestamp"]}}}
"""
LABEL = "Search this page"


def design(browser, root, launcher):
    layout = root / "hug.layout.toml"
    layout.write_bytes(BASE)
    command = [launcher, "hug", "design", "--web", "--no-open", "."]
    for saved in (False, True):
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1450, "height": 1120})
            expect(button(page, "Close canvas")).to_be_attached()
            click(page, "Activities Result")
            switch = page.get_by_role("switch", name=LABEL)
            expect(switch).to_be_attached()
            if saved:
                expect(switch).to_be_checked()
                assert "Workshop" in layout.read_text()
                continue
            switch.dispatch_event("click")
            expect(switch).to_be_checked()
            click(page, "Undo")
            expect(switch).not_to_be_checked()
            click(page, "Redo")
            expect(switch).to_be_checked()
            with exchange(page, "op", "adaptive_layout") as reviewed:
                click(page, "Review changes")
            reply = reviewed.value.json()["result"]
            assert "search = true" in reply["diff"]
            assert layout.read_bytes() == BASE
            expect(button(page, "Save changes")).to_be_enabled()
            with exchange(page, "op", "adaptive_layout") as saved_reply:
                click(page, "Save changes")
            assert saved_reply.value.json()["result"]["saved"]
            view = tomllib.loads(layout.read_text())["visual"][MODULE]["results"][
                READER
            ]["shared"]
            assert view == {
                "kind": "table",
                "fields": ["title", "timestamp"],
                "search": True,
            }
            safe(page)
    assert not (root / "imported").exists()


def app(browser, root, launcher):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", MODULE]) as page:
        page.set_viewport_size({"width": 1320, "height": 1080})
        submit = button(page, "Create Activity")
        expect(submit).to_be_enabled()
        seen = []
        page.on(
            "request",
            lambda r: (
                seen.append(r.post_data_json["action"]) if r.method == "POST" else None
            ),
        )
        for title in ("Pack", "Sort"):
            enter(page, "Title (required)", title)
            enter(page, "Author (required)", "Linden")
            with exchange(page, "action", "read"):
                submit.click()
        enter(page, LABEL, "Linden")
        expect(
            page.get_by_role("group", name="No matches on this page.")
        ).to_be_attached()
        enter(page, LABEL, "pAc")
        page.keyboard.press("Enter")
        expect(page.get_by_role("group", name="1 of 2 on this page")).to_be_attached()
        for width in (390, 1230):
            page.set_viewport_size({"width": width, "height": 1040})
            expect(page.get_by_role("textbox", name=LABEL)).to_have_value("pAc")
            assert "Title, Pack" in safe(page) and "Title, Sort" not in safe(page)
        click(page, "Clear search")
        expect(page.get_by_role("row", name="Title, Sort")).to_be_attached()
        assert seen == ["submit", "read"] * 2, seen
        assert (root / "calls").read_text() == "saved\nsaved\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        original = fixture(root)
        browser = playwright.chromium.launch()
        try:
            design(browser, root, args.launcher.resolve())
            app(browser, root, args.app_launcher.resolve())
            assert (root / MODULE).read_bytes() == original
        finally:
            browser.close()


if __name__ == "__main__":
    main()
