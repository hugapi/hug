"""Run against an isolated installed app-only launcher and Chromium."""

import argparse
import runpy
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory


def check(launcher):
    from playwright.sync_api import expect, sync_playwright

    here = Path(__file__).resolve().parent
    web = runpy.run_path(str(here / "test_browser.py"))
    with (
        TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        root = Path(folder)
        shutil.copyfile(
            here.parent / "examples/unique_journal/file.py", root / "file.py"
        )
        with web["session"](
            browser, [launcher, "hug", "web"], root, "file.py", 1350
        ) as (page, actions):
            box = page.get_by_role("textbox", name="Name").first
            for value in ("Reading", "reading", "Sketch"):
                box.dispatch_event("click", timeout=6000)
                expect(box).to_be_focused()
                web["frames"](page)
                page.keyboard.press("Control+a")
                page.keyboard.type(value, delay=38)
                expect(box).to_have_value(value)
                web["click"](page, "Create Activity")
                if value == "reading":
                    for _ in range(100):
                        if "already in use" in page.locator("body").aria_snapshot():
                            break
                        page.wait_for_timeout(50)
                    else:
                        raise AssertionError("Missing uniqueness correction")
                    expect(box).to_have_value(value)
                else:
                    expect(
                        page.get_by_role("cell", name="Name, " + value)
                    ).to_be_attached()
            assert actions == [
                "open",
                "read",
                "create_activity",
                "read",
                "create_activity",
                "create_activity",
                "read",
            ], actions
            print(actions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    check(parser.parse_args().launcher.resolve(strict=True))
