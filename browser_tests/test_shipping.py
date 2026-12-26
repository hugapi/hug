"""Exercise the installed CLI and the standalone shipping form in the selected browser."""

import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import browser_name, launch_browser

PROJECT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(PROJECT / "tests"), *sys.path]):
    from test_runtime import server_process


@contextmanager
def shipping_server():
    """Launch in a clean folder containing just the published example."""
    example = Path(__file__).resolve().parents[1] / "examples" / "shipping" / "file.py"
    with tempfile.TemporaryDirectory(prefix="hug shipping ") as folder:
        shutil.copy(example, folder)
        with ui_server(folder) as url:
            yield url


@contextmanager
def ui_server(folder, *options, target="calculate_shipping"):
    """Run the installed UI for an explicitly chosen local target."""
    binary = shutil.which("hug")
    if not binary:
        raise RuntimeError("Install the Hug wheel and activate its environment.")
    with tempfile.TemporaryDirectory() as log_dir:
        out, err = Path(log_dir) / "url", Path(log_dir) / "errors"
        with server_process(
            [binary, "ui", "--no-open", *options, target],
            cwd=folder,
            output=out,
            errors=err,
        ) as process:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and process.poll() is None:
                url = out.read_text().strip()
                if re.fullmatch(r"http://127\.0\.0\.1:\d+/", url):
                    yield url
                    return
                time.sleep(0.05)
            raise RuntimeError(
                f"Hug did not start: {out.read_text()} {err.read_text()}"
            )


class ShippingBrowserTests(unittest.TestCase):
    def test_keyboard_keeps_invalid_numbers_until_the_user_corrects_them(self):
        # A browser number spinner can drop the comma from 1,25 and send 125.
        # Use real keystrokes, and count entries into the application itself.
        with (
            tempfile.TemporaryDirectory() as folder,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            root = Path(folder)
            shutil.copy(PROJECT / "examples/shipping/file.py", root)
            (root / "app.py").write_text(
                """from pathlib import Path
import hug
from file import calculate_shipping

def quote(weight: float, boxes: int):
    with Path("calls").open("a") as log:
        print(weight, boxes, file=log)
    return calculate_shipping(weight) * boxes

@hug.page("/")
def home():
    return hug.form(quote)
""",
                encoding="utf-8",
            )
            log = root / "calls"
            for enhanced in (False, True):
                options = ("--web",) if enhanced else ()
                target = "app.py" if enhanced else "app.py:quote"
                with (
                    self.subTest(enhanced=enhanced),
                    ui_server(root, *options, target=target) as url,
                ):
                    log.unlink(missing_ok=True)
                    page = browser.new_page(java_script_enabled=enhanced)
                    page.goto(url)
                    weight = page.get_by_role("textbox", name="Weight")
                    boxes = page.get_by_role("textbox", name="Boxes")
                    expect(weight).to_have_attribute("inputmode", "decimal")
                    expect(boxes).to_have_attribute("inputmode", "numeric")
                    weight.press_sequentially("1,25")
                    page.keyboard.press("Tab")
                    page.keyboard.type("1k2")
                    with page.expect_response(
                        lambda response: response.request.method == "POST"
                    ) as post:
                        page.keyboard.press("Enter")
                    self.assertEqual(post.value.status, 400)
                    expect(weight).to_have_attribute("data-code", "invalid_float")
                    expect(boxes).to_have_attribute("data-code", "invalid_integer")
                    expect(weight).to_have_value("1,25")
                    expect(boxes).to_have_value("1k2")
                    expect(weight).to_have_accessible_description(
                        "Weight must be a finite number. Use a decimal point, for example 1.25."
                    )
                    self.assertFalse(log.exists())
                    summary = page.get_by_role("region", name="Check your submission")
                    expect(summary).to_be_focused()
                    links = summary.get_by_role("link")
                    expect(links).to_have_count(2)
                    for link in links.all():
                        page.keyboard.press("Tab")
                        expect(link).to_be_focused()
                    for control, value in ((weight, "+2.5"), (boxes, "2")):
                        page.keyboard.press("Tab")
                        expect(control).to_be_focused()
                        page.keyboard.press("ControlOrMeta+a")
                        page.keyboard.type(value)
                        expect(control).to_have_value(value)
                    page.keyboard.press("Enter")
                    expect(page.locator("form pre, #hug-result")).to_have_text("6.25")
                    self.assertEqual(log.read_text().splitlines(), ["2.5 2"])
                    page.close()

    def test_error_link_accepts_immediate_keyboard_edits(self):
        helper = (PROJECT / "crates/hug-render/src/error-focus.js").read_text("utf-8")
        with (
            shipping_server() as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            page = browser.new_page()
            header = "content-security-policy"
            initial = page.goto(url)
            self.assertEqual(initial.headers["cache-control"], "no-store")
            policy = initial.headers[header]
            self.assertNotIn("script-src", policy)
            expect(page.locator("script")).to_have_count(0)
            weight = page.get_by_label("Weight")
            nonces = set()
            page.keyboard.press("Tab")
            for draft in ("", "10x"):
                expect(weight).to_have_value(draft)
                with page.expect_response(lambda r: r.request.method == "POST") as post:
                    page.keyboard.press("Enter")
                response = post.value
                self.assertEqual(response.status, 400)
                self.assertEqual(response.headers["cache-control"], "no-store")
                match = re.fullmatch(
                    re.escape(policy) + r"; script-src 'nonce-([0-9a-f]{64})'",
                    response.headers[header],
                )
                self.assertIsNotNone(match)
                nonce = match[1]
                self.assertNotIn(nonce, nonces)
                nonces.add(nonce)
                expect(page.locator("script")).to_have_count(1)
                self.assertIn(
                    f'<script nonce="{nonce}">{helper}</script>', response.text()
                )
                expect(page.locator("#hug-errors")).to_be_focused()
                page.keyboard.press("Tab")
                page.keyboard.press("Enter")
                expect(weight).to_be_focused()
                self.assertEqual(page.url, url)
                if not draft:
                    page.keyboard.type("10x")
            page.keyboard.press("End")
            page.keyboard.press("Backspace")
            page.keyboard.type(".5")
            expect(weight).to_have_value("10.5")
            with page.expect_response(lambda r: r.request.method == "POST") as post:
                page.keyboard.press("Enter")
            expect(page.locator("#hug-result")).to_have_text("13.125")
            self.assertEqual(post.value.headers["cache-control"], "no-store")
            self.assertEqual(post.value.headers[header], policy)
            expect(page.locator("script")).to_have_count(0)

    def test_tab_past_the_error_link_to_edit_weight(self):
        # First steps uses ordinary Tab order, including in WebKit.
        with (
            shipping_server() as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            page = browser.new_page(java_script_enabled=False)
            page.goto(url)
            weight = page.get_by_label("Weight")
            page.keyboard.press("Tab")
            expect(weight).to_be_focused()
            page.keyboard.press("Enter")
            summary = page.get_by_role("region", name="Check your submission")
            expect(summary).to_be_focused()

            page.keyboard.press("Tab")
            expect(summary.get_by_role("link")).to_be_focused()
            page.keyboard.press("Tab")
            expect(weight).to_be_focused()
            expect(weight).to_have_accessible_description("Weight is required.")
            page.keyboard.type("10")
            expect(weight).to_have_value("10")
            page.keyboard.press("Tab")
            expect(page.get_by_role("checkbox", name="International")).to_be_focused()
            page.keyboard.press("Space")
            page.keyboard.press("Tab")
            expect(
                page.get_by_role("button", name="Calculate Shipping")
            ).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#hug-result")).to_have_text("45.0")
            expect(summary).to_have_count(0)

    def test_repair_preserves_existing_text_without_scripts(self):
        # A fragment can focus a field without a working caret in WebKit.
        # Return through normal keyboard focus and collapse any selection
        # before editing just the last character of the retained draft.
        with shipping_server() as url, sync_playwright() as playwright:
            browser = launch_browser(playwright)
            try:
                page = browser.new_page(java_script_enabled=False)
                page.goto(url)
                weight = page.get_by_label("Weight")
                page.keyboard.press("Tab")
                expect(weight).to_be_focused()
                page.keyboard.press("Enter")
                summary = page.locator("#hug-errors")
                expect(summary).to_be_focused()
                expect(weight).to_have_accessible_description("Weight is required.")
                page.keyboard.press("Tab")
                page.keyboard.press("Tab")
                expect(weight).to_be_focused()
                page.keyboard.type("10x")
                page.keyboard.press("Enter")
                expect(summary).to_be_focused()
                page.keyboard.press("Tab")
                link = summary.get_by_role("link")
                expect(link).to_be_focused()
                page.keyboard.press("Enter")
                expect(weight).to_be_focused()
                expect(weight).to_have_value("10x")
                expect(weight).to_have_accessible_description(
                    "Weight must be a finite number. Use a decimal point, for example 1.25."
                )
                page.keyboard.press("Shift+Tab")
                expect(link).to_be_focused()
                page.keyboard.press("Tab")
                expect(weight).to_be_focused()
                page.keyboard.press("ArrowRight")
                page.keyboard.press("Backspace")
                expect(weight).to_have_value("10")
                page.keyboard.type(".5")
                expect(weight).to_have_value("10.5")
                page.keyboard.press("Enter")
                expect(page.get_by_role("region", name="Result")).to_contain_text(
                    "13.125"
                )
            finally:
                browser.close()

    def test_keyboard_submission_and_recovery(self):
        with shipping_server() as url, sync_playwright() as playwright:
            browser = launch_browser(playwright)
            try:
                for width in (960, 320):
                    with self.subTest(width=width):
                        page = browser.new_page(
                            viewport={"width": width, "height": 740},
                            java_script_enabled=False,
                        )
                        try:
                            self.exercise_form(page, width, url)
                        finally:
                            page.close()
            finally:
                browser.close()

    def exercise_form(self, page, width, url):
        def check_layout(state):
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"), width
            )
            if directory := os.environ.get("HUG_SCREENSHOTS"):
                page.screenshot(
                    path=Path(directory) / f"shipping-{width}-{state}.png",
                    full_page=True,
                )

        page.goto(url)
        expect(page.get_by_role("heading", name="Calculate Shipping")).to_be_visible()
        weight = page.get_by_label("Weight")
        international = page.get_by_role("checkbox", name="International")
        action = page.get_by_role("button", name="Calculate Shipping")
        result = page.get_by_role("region", name="Result")
        expect(result).to_have_count(0)
        expect(international).not_to_be_checked()
        check_layout("initial")

        page.keyboard.press("Tab")
        expect(weight).to_be_focused()
        page.keyboard.type("10")
        page.keyboard.press("Tab")
        expect(international).to_be_focused()
        page.keyboard.press("Tab")
        expect(action).to_be_focused()
        page.keyboard.press("Enter")
        expect(result).to_contain_text("12.5")
        expect(page).to_have_title("Result · Calculate Shipping")
        expect(result.locator("pre")).to_be_in_viewport(ratio=1)
        page.keyboard.press("Tab")
        expect(weight).to_be_focused()

        # A failed submission must replace the old answer, preserve the
        # checkbox and focus the recovery path before the next retry.
        weight.fill("")
        international.check()
        with page.expect_response(lambda res: res.request.method == "POST") as response:
            action.click()
        self.assertEqual(response.value.status, 400)
        summary = page.locator("#hug-errors")
        expect(summary).to_be_focused()
        expect(page).to_have_title("Calculate Shipping")
        expect(result).to_have_count(0)
        expect(international).to_be_checked()
        expect(weight).to_have_attribute("aria-invalid", "true")
        expect(weight).to_have_accessible_description("Weight is required.")
        check_layout("error")

        summary.get_by_role("link").click()
        expect(weight).to_be_focused()
        if browser_name() == "webkit":
            # See WebKitFragmentTests. Restore the editing selection.
            page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("10")
        page.keyboard.press("Enter")
        expect(result.locator("pre")).to_have_text(re.compile(r"^45(?:\.0+)?$"))
        expect(summary).to_have_count(0)
        expect(international).to_be_checked()
        self.assertEqual(page.url, url)
        check_layout("result")
        if width == 320:
            page.emulate_media(forced_colors="active")
            page.evaluate("document.documentElement.style.fontSize = '200%'")
            check_layout("large-text")


def _webkit_expected_failure(test):
    return unittest.expectedFailure(test) if browser_name() == "webkit" else test


class WebKitFragmentTests(unittest.TestCase):
    def setUp(self):
        # Keep launch, focus, control typing and the actual HTTP error page
        # outside expectedFailure. Only one precise assertion may fail.
        with (
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            shipping_server() as url,
        ):
            markup = '<a href="#a">Weight</a><input id="a">'
            control = browser.new_page(java_script_enabled=False)
            control.set_content(markup)
            control.keyboard.press("Tab")
            control.keyboard.press("Tab")
            control.keyboard.type("12")
            self.assertEqual(control.locator("#a").input_value(), "12")

            def after_link(page, link, field):
                page.keyboard.press("Tab")
                expect(link).to_be_focused()
                page.keyboard.press("Enter")
                expect(field).to_be_focused()
                page.keyboard.type("12")
                return field.input_value()

            minimal = browser.new_page(java_script_enabled=False)
            minimal.set_content(markup)
            self.value = after_link(
                minimal, minimal.get_by_role("link"), minimal.locator("#a")
            )
            self.assertIn(self.value, ("", "12"), "Unexpected partial keyboard input")

            shipping = browser.new_page(java_script_enabled=False)
            shipping.goto(url)
            shipping.keyboard.press("Tab")
            weight = shipping.get_by_label("Weight")
            expect(weight).to_be_focused()
            with shipping.expect_response(lambda r: r.request.method == "POST") as post:
                shipping.keyboard.press("Enter")
            self.assertEqual(post.value.status, 400)
            summary = shipping.get_by_role("region", name="Check your submission")
            expect(summary).to_be_focused()
            link = summary.get_by_role("link")
            expect(link).to_have_attribute("href", "#" + weight.get_attribute("id"))
            self.assertEqual(
                after_link(shipping, link, weight),
                self.value,
                "Installed no-script behavior differs from the minimal HTML probe",
            )

    @_webkit_expected_failure
    def test_typing_immediately_after_a_native_link_to_an_input(self):
        # Unexpected success means the WebKit selection workaround needs review.
        self.assertEqual(self.value, "12")


class SyntheticPreviewTests(unittest.TestCase):
    def test_preview_stays_local_even_with_enter(self):
        docs = Path(__file__).resolve().parents[1] / "docs/presentation.md"
        sample = (
            docs.read_text(encoding="utf-8").split("```toml\n", 1)[1].split("```", 1)[0]
        )
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
            project = Path(folder)
            (project / "file.py").write_text(
                'raise AssertionError("preview must not import")\n'
                "def calculate_shipping(weight: float, international: bool = False):\n"
                '    """Calculate the cost of shipping a package."""\n'
                '    raise AssertionError("preview must not invoke")\n'
            )
            settings = project / "file.hug.toml"
            settings.write_text(sample)
            browser = launch_browser(playwright)
            try:
                with ui_server(project, "--preview") as url:
                    for width in (960, 320):
                        page = browser.new_page(
                            viewport={"width": width, "height": 800},
                            java_script_enabled=False,
                        )
                        try:
                            requests = []
                            page.on(
                                "request", lambda r, log=requests: log.append(r.method)
                            )
                            self.assertEqual(page.goto(url).status, 200)
                            expect(
                                page.get_by_text("Example result", exact=True)
                            ).to_be_visible()
                            expect(
                                page.get_by_role("button", name="Get quote")
                            ).to_be_disabled()
                            self.assertLessEqual(
                                page.locator("body").evaluate("b => b.scrollWidth"),
                                width,
                            )
                            shot = os.getenv("HUG_PREVIEW_CAPTURE")
                            if shot:
                                page.screenshot(
                                    path=f"{shot}-{width}.png", full_page=True
                                )
                            page.keyboard.press("Tab")
                            expect(page.get_by_role("checkbox")).to_be_focused()
                            page.keyboard.press("Tab")
                            weight = page.get_by_role("textbox", name="Weight")
                            expect(weight).to_be_focused()
                            expect(weight).to_have_value("10")
                            weight.fill("17")
                            page.keyboard.press("Enter")
                            expect(weight).to_have_value("17")
                            self.assertEqual(requests, ["GET"])
                        finally:
                            page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
