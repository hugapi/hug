"""Verify successful clearing through the unfocused browser textbox."""

import argparse
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory


def check(launcher):
    from playwright.sync_api import expect, sync_playwright

    here = Path(__file__).resolve().parent
    web = runpy.run_path(str(here / "test_browser.py"))
    board = (here.parent / "examples/board/board.py").read_text()
    with (
        TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        root = Path(folder)
        (root / "board.py").write_text(
            board.replace('focus_on_success="text",', "")
            .replace("refresh_every=30,", "")
            .replace("create_post,", "create_post, button='Post',")
        )
        with web["session"](
            browser, [launcher, "hug", "web"], root, "board.py", 1320
        ) as (page, actions):
            web["type_in"](page, "Email", "marin@example.test")
            web["type_in"](page, "Text", "Bring extra chair")
            page.get_by_role("button", name="Post", exact=True).click(timeout=5000)
            expect(
                page.get_by_role("group", name="Bring extra chair").first
            ).to_be_attached()
            text = page.get_by_role("textbox", name="Text")
            expect(text).not_to_be_focused()
            expect(text).to_have_value("")
            expect(page.get_by_role("textbox", name="Email")).to_have_value(
                "marin@example.test"
            )
            print(actions)
            assert actions == ["open", "read", "create_post", "read"], actions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    check(parser.parse_args().launcher.resolve(strict=True))
