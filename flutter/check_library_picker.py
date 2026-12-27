"""Exercise library review against an installed Flutter pair and Chromium."""

import argparse
import runpy
import tempfile
from pathlib import Path

helper = runpy.run_path(str(Path(__file__).with_name("test_browser.py")))


def exercise(browser, cli, folder, target):
    from playwright.sync_api import expect

    with helper["session"](browser, [cli, "web"], folder, target) as (page, actions):
        click = helper["click"]
        compiled = target == "math"
        if compiled:
            helper["type_in"](page, "Function name", "sqrt")
            page.keyboard.press("Enter")
            click(page, "Review inspection")
            click(page, "Trust and inspect")
        else:
            helper["type_in"](page, "Filter this list", "isleap")
            page.get_by_role("button", name="isleap(year)").dispatch_event("click")

        review = page.get_by_role("button", name="Review form")
        expect(review).to_be_disabled()
        page.get_by_role(
            "checkbox", name="x as float" if compiled else "year as int"
        ).dispatch_event("click")
        expect(review).to_be_enabled()
        click(page, "Review form")
        click(page, "Cancel")
        expect(page.get_by_role("button", name="Cancel")).not_to_be_attached()
        before = ["open", "browse"] + (["inspect"] if compiled else [])
        assert actions == before, actions
        click(page, "Review form")
        click(page, "Trust and open")
        helper["type_in"](
            page, "X" if compiled else "Year", "81" if compiled else "2024"
        )
        assert actions == [*before, "activate"], actions
        title = "Sqrt" if compiled else "Isleap"
        click(page, title)
        expect(
            page.get_by_role("group").get_by_text(
                "9.0" if compiled else "true", exact=True
            )
        ).to_be_attached()
        assert actions == [*before, "activate", title.lower()], actions


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "hug", type=Path, help="Installed CLI with the Flutter renderer"
    )
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=args.chromium) as browser,
    ):
        for target in ("calendar", "math"):
            exercise(browser, args.hug.absolute(), folder, target)
            print(target, "passed")


if __name__ == "__main__":
    main()
