"""Exercise the user-facing review and a private managed Flutter web launch."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import fixture, exchange, click, canvas, MODULE


def managed(browser, root, start):
    original = fixture(root)
    with visit(
        browser, root, [start, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        canvas(page)
        page.get_by_role("button", name="Field activity.author").first.dispatch_event(
            "click"
        )
        focused = "Run from field create_activity.activity.author"
        click(page, focused)
        with exchange(page, "op", "adaptive_run_review") as event:
            click(page, "Browser")
        requested = event.value.request.post_data_json
        actual = event.value.json()["result"]
        assert (
            requested["focus"]
            == actual["focus"]
            == {"kind": "field", "name": "create_activity", "field": "activity.author"}
        )
        assert actual["visual_revision"] == requested["visual_revision"]
        expect(button(page, "Trust and run")).to_be_attached()
        assert not (root / "imported").exists()
        click(page, "Cancel")
        click(page, focused)
        click(page, "Browser")
        with exchange(page, "op", "adaptive_run") as event:
            click(page, "Trust and run")
        assert "focus" not in event.value.request.post_data_json
        active = event.value.json()["result"]
        assert active["running"]
        address = active["url"]
        assert urlsplit(address).hostname == "127.0.0.1"
        app = browser.new_page()
        app.route(
            "**/*",
            lambda r: (
                r.continue_()
                if urlsplit(r.request.url).netloc == urlsplit(address).netloc
                else r.abort()
            ),
        )
        app.goto(address)
        expect(app.get_by_role("textbox", name="Author")).to_be_focused(timeout=10000)
        assert (root / "imported").is_file() and not (root / "calls").exists()
        app.close()
        click(page, "Stop app")
        expect(button(page, "Browser")).to_be_attached()
        assert (root / MODULE).read_bytes() == original


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            managed(browser, Path(directory), Path(sys.argv[1]).resolve())
        finally:
            browser.close()
    print("Verified cancellation, saved field focus and no submission on launch.")
