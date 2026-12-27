"""Check explicit drafts on the installed Flutter Web client, including keyboard use."""

import argparse
import runpy
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "test_browser.py"))
session, click, type_in = (helpers[name] for name in ("session", "click", "type_in"))


def exercise(browser, command, root):
    shipping = (HERE.parent / "examples/quotes/file.py").read_text(encoding="utf-8")
    (root / "file.py").write_text(
        shipping.replace(".returns(45)", ".returns(9135722268345)").replace(
            "    if weight < 0:",
            """    from pathlib import Path
    with Path("calls").open("a") as calls:
        print(weight, international, file=calls)
    if weight < 0:""",
        ),
        encoding="utf-8",
    )
    calls = root / "calls"
    with session(browser, command, root, "quote_shipping", 375) as (page, actions):
        weight = page.get_by_role("textbox", name="Weight")
        international = page.get_by_role("checkbox", name="International")
        type_in(page, "Weight", "17")
        click(page, "Load example")
        click(page, "International")
        click(page, "Keep draft")
        weight.dispatch_event("click")
        expect(weight).to_have_value("17")
        click(page, "Load example")
        click(page, "International")
        click(page, "Replace draft")
        expect(weight).to_be_focused()
        expect(weight).to_have_value("10")
        expect(international).to_be_checked()
        assert actions == ["open"] and not calls.exists()
        assert "9135722268345" not in page.locator("body").aria_snapshot()
        click(page, "Quote Shipping")
        expect(
            page.locator("flt-semantics").get_by_text("45.0", exact=True)
        ).to_be_attached()
        assert calls.read_text().splitlines() == ["10.0 True"]
        click(page, "Load example")
        click(page, "Empty")
        expect(weight).to_be_focused()
        expect(weight).to_have_value("0")
        expect(international).not_to_be_checked()
        expect(
            page.locator("flt-semantics").get_by_text("45.0", exact=True)
        ).to_have_count(0)
        assert actions == ["open", "quote_shipping"], actions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path)
    launcher = parser.parse_args().launcher
    command = (
        [launcher.resolve(), "hug", "web", "--flutter"]
        if launcher
        else [sys.executable, "-IB", HERE / "runtime.py", "--web"]
    )
    with (
        tempfile.TemporaryDirectory() as root,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        exercise(browser, command, Path(root))
    print(
        "Flutter loaded inert public inputs, kept the draft on cancel and submitted only once."
    )
