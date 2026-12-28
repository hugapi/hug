"""Focus one saved section child, then change its structure and re-review."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_section_routes_native import DISPLAY, SOURCE, TABLE
from rehearse_visual import click, exchange


def exercise(browser, launcher, code, address, title, stale=False):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "app.py"
        source.write_bytes(code)
        with visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "app.py"]
        ) as page:
            page.set_viewport_size({"width": 1530, "height": 1800})

            def review():
                click(page, "Run from component " + address)
                with exchange(page, "op", "runreview") as event:
                    click(page, "Browser")
                result = event.value.json()["result"]
                assert result["focus_node"] == address
                focus = result["page_context"]["focus"]
                assert focus["section"] == "intro"
                assert focus["kind"] == ("table" if title is None else "heading")
                if title is None:
                    assert focus["target"] == "inventory" and focus["key"] == "shelf"
                expect(button(page, "Trust and run")).to_be_enabled()
                assert set(root.iterdir()) == {source}

            review()
            if stale:
                source.write_bytes(
                    code.replace(
                        b"hug.heading(title, level=2)",
                        b"hug.row(hug.heading(title, level=2))",
                    )
                )
                with exchange(page, "op", "run") as denied:
                    click(page, "Trust and run")
                assert not denied.value.json()["ok"] and set(root.iterdir()) == {source}
                source.write_bytes(code)
                click(page, "Check status")
                expect(button(page, "Browser")).to_be_enabled()
                click(page, "Close")
                review()
            with exchange(page, "op", "run") as event:
                click(page, "Trust and run")
            active = event.value.json()["result"]
            assert active["running"] and urlsplit(active["url"]).hostname == "127.0.0.1"
            try:
                with page.context.expect_page() as opened:
                    button(page, "Open app in browser").click()
                app = opened.value
                try:
                    app.wait_for_load_state()
                    assert urlsplit(app.url).netloc == urlsplit(active["url"]).netloc
                    if title is not None:
                        expect(
                            app.get_by_role("heading", name=title, exact=True)
                        ).to_be_focused(timeout=14000)
                    else:
                        focus = app.locator("flt-semantics:focus")
                        expect(
                            focus.get_by_role("button", name="Refresh")
                        ).to_be_attached(timeout=14000)
                finally:
                    app.close()
            finally:
                with exchange(page, "op", "stop") as event:
                    click(page, "Stop app")
                assert not event.value.json()["result"]["running"]
        assert source.read_bytes() == code and (root / "imported").exists()
        assert not (root / "written").exists()
        assert (root / "read").exists() == (b"hug.table(" in code)
        print(address, title or "shelf", flush=True)


if __name__ == "__main__":
    launcher = Path(sys.argv[1]).resolve(strict=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            exercise(browser, launcher, DISPLAY, "0.2.0", "Loan desk", True)
            nested = DISPLAY.replace(
                b"hug.heading(title, level=2)", b"hug.row(hug.heading(title, level=2))"
            )
            exercise(browser, launcher, nested, "0.2.0.0", "Loan desk")
            table = SOURCE.replace(b"CONTROL", TABLE)
            exercise(browser, launcher, table, "0.1.0", "Gallery desk")
            exercise(browser, launcher, table, "0.1.1", None)
        finally:
            browser.close()
