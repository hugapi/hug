"""Review an untyped library function and import it only through the trust step."""

import math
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
def library_browser(target, *, project=None):
    binary = shutil.which("hug")
    if not binary:
        raise RuntimeError(
            "Activate the environment containing the installed Hug wheel."
        )
    with tempfile.TemporaryDirectory(prefix="hug library ") as folder:
        out, err = Path(folder) / "url", Path(folder) / "errors"
        with server_process(
            [binary, "web", "--html", "--no-open", target],
            cwd=project or folder,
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
    def open_form(self, page, url):
        trust = page.get_by_role("button", name="Trust and open form in a new tab")
        trust.focus()
        with page.context.expect_page() as popup:
            page.keyboard.press("Enter")
        ready = popup.value
        expect(ready.get_by_role("heading", name="Form ready")).to_be_visible()
        link = ready.get_by_role("link", name="Open the form")
        form = link.get_attribute("href")
        self.assertRegex(form, r"^http://127\.0\.0\.1:\d+/$")
        self.assertNotEqual(urlsplit(form).port, urlsplit(url).port)
        link.press("Enter")
        expect(ready).to_have_url(form)
        return ready, form

    def test_review_type_open_form_and_submit(self):
        with (
            library_browser("calendar.isleap") as url,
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
            ready, form = self.open_form(page, url)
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

    @unittest.skipUnless(
        getattr(math, "__file__", None), "No file-backed math extension"
    )
    def test_inspect_compiled_signature_then_choose_type_and_correct_input(self):
        with (
            library_browser("math.sqrt") as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context(java_script_enabled=False) as context,
        ):
            posts = []
            context.on(
                "request",
                lambda req: posts.append(req.url) if req.method == "POST" else None,
            )
            page = context.new_page()
            page.goto(url)
            inspect = page.get_by_role("button", name="Trust and inspect signature")
            expect(inspect).to_be_visible()
            self.assertEqual(posts, [])
            with context.expect_page() as popup:
                inspect.press("Enter")
            reviewed = popup.value
            expect(
                reviewed.get_by_role("heading", name="Inspected math.sqrt")
            ).to_be_visible()
            choice = reviewed.get_by_role("combobox", name="Type for x")
            expect(choice).to_have_value("")
            choice.select_option("float")
            self.assertEqual(posts, [url + "inspect"])
            ready, form = self.open_form(reviewed, url)
            x = ready.get_by_role("textbox", name="X", exact=True)
            expect(x).to_be_empty()
            expect(x).to_have_attribute("inputmode", "decimal")
            self.assertEqual(posts, [url + "inspect", url + "open"])

            x.fill("81")
            x.press("Enter")
            result = ready.locator("#hug-result")
            expect(result).to_have_text("9.0")
            x.fill("1,25")
            x.press("Enter")
            expect(x).to_have_attribute("data-code", "invalid_float")
            expect(x).to_have_value("1,25")
            expect(result).to_have_count(0)
            x.fill("100")
            x.press("Enter")
            expect(result).to_have_text("10.0")
            self.assertEqual(posts, [url + "inspect", url + "open", form, form, form])
            expect(choice).to_have_value("float")
