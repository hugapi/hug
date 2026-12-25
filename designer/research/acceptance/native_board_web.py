"""Web half of the interleaved desktop and web board exercise."""

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def exercise(page, cli, python):
    table = page.get_by_role("table")
    email = page.get_by_label("Email")
    text = page.get_by_label("Text")
    button = page.get_by_role("button", name="Create Post")
    expect(table).to_contain_text("Second seed")
    email.fill("incomplete")
    text.fill("From browser")
    button.press("Enter")
    expect(page.locator(".errors")).to_be_focused()
    expect(email).to_have_attribute("data-code", "invalid_email")
    page.locator(".errors a").press("Enter")
    expect(email).to_be_focused()
    expect(text).to_have_value("From browser")
    expect(table).to_contain_text("Second seed")
    page.get_by_role("link", name="Older").press("Enter")
    expect(table).to_contain_text("First seed")
    older = page.url
    email.fill("web@example.org")
    text.fill("From browser")
    env = dict(os.environ, HUG_PYTHON=python, QT_QPA_PLATFORM="offscreen")
    with subprocess.Popen([cli, "ui", "--native", "instrumented.py"], env=env) as child:
        try:
            deadline = time.monotonic() + 12
            while not Path("native-saved").exists():
                assert child.poll() is None and time.monotonic() < deadline
                page.wait_for_timeout(25)
            expect(text).to_be_focused()
            with page.expect_response(lambda r: "x-hug-table" in r.request.headers):
                page.get_by_role("link", name="Refresh").press("Enter")
            expect(page.locator(".announce")).to_have_text("Table refreshed.")
            assert page.url == older
            expect(table).to_contain_text("First seed")
            page.get_by_role("link", name="Newest").press("Enter")
            expect(table).to_contain_text("From desktop")
            expect(text).to_have_value("From browser")
            button.press("Enter")
            expect(table).to_contain_text("From browser")
            expect(text).to_have_value("")
            expect(text).to_be_focused()
            expect(email).to_have_value("web@example.org")
            expect(table.get_by_role("columnheader")).to_have_text(["Created", "Text"])
            assert "@example.org" not in table.inner_text()
            Path("web-saved").touch()
            assert child.wait(timeout=10) == 0 and Path("finished").exists()
        finally:
            if child.poll() is None:
                child.terminate()
    page.reload()
    for index, value in enumerate(
        ["From browser", "From desktop", "Second seed", "First seed"]
    ):
        if index:
            page.get_by_role("link", name="Older").press("Enter")
        expect(table).to_contain_text(value)
    expect(page.get_by_role("link", name="Older")).to_have_count(0)


if __name__ == "__main__":
    url, cli, python = sys.argv[1:]
    if (
        urlsplit(url).hostname != "127.0.0.1"
        or os.getenv("QT_QPA_PLATFORM") != "offscreen"
    ):
        raise SystemExit("Use native_board.py in an offscreen test environment.")
    with sync_playwright() as p:
        browser = getattr(p, os.environ.get("GUIBUILDER_BROWSER", "chromium")).launch()
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        exercise(page, cli, python)
        browser.close()
