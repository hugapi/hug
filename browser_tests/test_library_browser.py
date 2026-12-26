"""Review an untyped library function and import it only through the trust step."""

import os
import re
import shutil
import signal
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import server_process
else:
    from test_shipping import server_process


@contextmanager
def library_browser():
    binary = shutil.which("hug")
    if not binary:
        raise RuntimeError(
            "Activate the environment containing the installed Hug wheel."
        )
    with tempfile.TemporaryDirectory(prefix="hug library ") as folder:
        out, err = Path(folder) / "url", Path(folder) / "errors"
        with server_process(
            [binary, "web", "--no-open", "calendar.isleap"],
            cwd=folder,
            output=out,
            errors=err,
        ) as process:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and process.poll() is None:
                url = out.read_text().strip()
                if re.fullmatch(r"http://127\.0\.0\.1:\d+/", url):
                    try:
                        yield url
                    finally:
                        # Ctrl+C lets the catalog retire the separate form worker.
                        if os.name != "nt" and process.poll() is None:
                            process.send_signal(signal.SIGINT)
                            process.wait(timeout=8)
                    return
                time.sleep(0.05)
            raise RuntimeError(err.read_text(errors="replace") or "No library URL.")


class LibraryBrowser(unittest.TestCase):
    def test_review_type_open_form_and_submit(self):
        with (
            library_browser() as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context() as context,
        ):
            posts = []
            context.on(
                "request",
                lambda req: posts.append(req.url) if req.method == "POST" else None,
            )
            page = context.new_page()
            page.goto(url)
            choice = page.get_by_role("combobox", name="Type for year")
            expect(choice).to_have_value("")
            choice.select_option("int")
            expect(choice).to_have_value("int")
            self.assertEqual(posts, [])
            trust = page.get_by_role("button", name="Trust and open form in a new tab")
            trust.focus()
            with context.expect_page() as popup:
                page.keyboard.press("Enter")
            ready = popup.value
            expect(ready.get_by_role("heading", name="Form ready")).to_be_visible()
            self.assertEqual(posts, [url + "open"])
            link = ready.get_by_role("link", name="Open the form")
            form = link.get_attribute("href")
            self.assertRegex(form, r"^http://127\.0\.0\.1:\d+/$")
            self.assertNotEqual(urlsplit(form).port, urlsplit(url).port)
            link.press("Enter")
            expect(ready).to_have_url(form)
            year = ready.get_by_role("textbox", name="Year")
            expect(year).to_be_empty()
            expect(ready.locator("#hug-result")).to_have_count(0)
            self.assertEqual(posts, [url + "open"])
            for value, expected in (("1900", "false"), ("2000", "true")):
                year.fill(value)
                year.press("Enter")
                expect(ready.locator("#hug-result")).to_have_text(expected)
            self.assertEqual(posts, [url + "open", form, form])
            expect(choice).to_have_value("int")
