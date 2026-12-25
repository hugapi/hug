"""Keyboard workflows with author styles removed or CSS zoom doubled."""

import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from . import test_shipping, test_tracker
    from .dev_server import DevServerTests
else:
    import test_shipping
    import test_tracker
    from dev_server import DevServerTests

VIEWPORT = {"width": 640, "height": 800}


def presentation(page, mode):
    # Playwright runs this probe even with application JavaScript disabled.
    # Reapply after each native navigation. CSS zoom leaves media queries alone.
    if mode == "unstyled":
        count = page.evaluate("""() => {
            for (const sheet of document.styleSheets) sheet.disabled = true;
            return document.styleSheets.length;
        }""")
        if not count:
            raise AssertionError("No author stylesheets were found")
    else:
        page.evaluate("document.documentElement.style.zoom = '2'")
        expect(page.locator("html")).to_have_css("zoom", "2")


def tab(page, target):
    page.keyboard.press("Tab")
    expect(target).to_be_focused()
    expect(target).to_be_in_viewport()


def check_layout(page, mode):
    if mode == "unstyled":
        if not page.evaluate("Array.from(document.styleSheets).every(s => s.disabled)"):
            raise AssertionError("Author styles unexpectedly returned")
    else:
        root = page.locator("html")
        expect(root).to_have_css("zoom", "2")
        width, available = root.evaluate("el => [el.scrollWidth, el.clientWidth]")
        if width > available + 1:
            raise AssertionError(f"Page overflow at CSS zoom: {width} > {available}")


class StandaloneTests(unittest.TestCase):
    def test_native_shipping_correction_without_app_scripts(self):
        with (
            test_shipping.shipping_server() as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            for mode in ("unstyled", "zoom"):
                with self.subTest(mode=mode):
                    page = browser.new_page(
                        java_script_enabled=False, viewport=VIEWPORT
                    )
                    page.goto(url)
                    presentation(page, mode)
                    weight = page.get_by_label("Weight")
                    tab(page, weight)
                    tab(page, page.get_by_label("International"))
                    page.keyboard.press("Space")
                    tab(page, page.get_by_role("button", name="Calculate Shipping"))
                    page.keyboard.press("Enter")
                    summary = page.get_by_role("region", name="Check your submission")
                    expect(summary).to_be_focused()
                    presentation(page, mode)
                    tab(page, summary.get_by_role("link"))
                    tab(page, weight)
                    expect(weight).to_have_accessible_description("Weight is required.")
                    check_layout(page, mode)
                    page.keyboard.type("10")
                    page.keyboard.press("Enter")
                    result = page.get_by_role("region", name="Result")
                    expect(result).to_contain_text("45.0")
                    presentation(page, mode)
                    expect(summary).to_have_count(0)
                    check_layout(page, mode)
                    page.close()


class BoardTests(DevServerTests):
    def test_live_rows_do_not_interrupt_typing(self):
        source = Path(__file__).resolve().parents[1] / "examples/board/board.py"
        self.start_dev(source.read_text(encoding="utf-8"))
        for mode in ("unstyled", "zoom"):
            with self.subTest(mode=mode):
                reader = self.browser.new_page(viewport=VIEWPORT)
                reader.clock.install()
                reader.goto(self.url)
                presentation(reader, mode)
                tab(reader, reader.get_by_label("Email"))
                draft = reader.get_by_label("Text")
                tab(reader, draft)
                reader.keyboard.type("Keep draft")
                for _ in "draft":
                    reader.keyboard.press("ArrowLeft")
                writer = self.browser.new_page(
                    viewport=VIEWPORT, java_script_enabled=False
                )
                writer.goto(self.url)
                presentation(writer, mode)
                email = writer.get_by_label("Email")
                text = writer.get_by_label("Text")
                tab(writer, email)
                writer.keyboard.type("writer@example.org")
                tab(writer, text)
                message = f"Posted from {mode}"
                writer.keyboard.type(message)
                tab(writer, writer.get_by_role("button", name="Create Post"))
                writer.keyboard.press("Enter")
                expect(writer.get_by_role("table")).to_contain_text(message)
                presentation(writer, mode)
                expect(text).to_be_focused()
                expect(text).to_have_value("")
                expect(email).to_have_value("writer@example.org")
                check_layout(writer, mode)
                reader.bring_to_front()
                reader.clock.fast_forward(31_000)
                expect(reader.get_by_role("table")).to_contain_text(message)
                expect(draft).to_be_focused()
                reader.keyboard.type("this ")
                expect(draft).to_have_value("Keep this draft")
                self.assertNotIn("writer@example.org", reader.content())
                check_layout(reader, mode)
                reader.close()
                writer.close()


class TrackerTests(unittest.TestCase):
    setUp = test_tracker.TrackerTests.setUp

    def test_denial_keeps_a_copyable_draft_and_retires_private_rows(self):
        for mode, token in (("unstyled", self.ada), ("zoom", self.lin)):
            with self.subTest(mode=mode):
                page = self.browser.new_page(viewport=VIEWPORT)
                headers = {"Authorization": f"Bearer {token}"}
                page.set_extra_http_headers(headers)
                page.goto(self.url)
                presentation(page, mode)
                title = page.get_by_role("textbox", name="Title")
                tab(page, title)
                page.keyboard.type("Stored issue")
                page.keyboard.press("Enter")
                expect(page.get_by_role("table")).to_contain_text("Stored issue")
                expect(title).to_be_focused()
                action = page.get_by_role("button", name="Open issue")
                if mode == "zoom":
                    # Three columns of at least 8rem exceed the effective width.
                    tab(page, action)
                    table = page.get_by_role("region", name="My Issues rows")
                    tab(page, table)
                    self.assertTrue(
                        table.evaluate("el => el.scrollWidth > el.clientWidth")
                    )
                    expect(table).to_have_js_property("scrollLeft", 0)
                    page.keyboard.press("ArrowRight")
                    expect(table).not_to_have_js_property("scrollLeft", 0)
                    expect(table).to_be_focused()
                    check_layout(page, mode)
                    page.keyboard.press("Shift+Tab")
                    expect(action).to_be_focused()
                    page.keyboard.press("Shift+Tab")
                    expect(title).to_be_focused()
                page.keyboard.type("Pending issue")
                tab(page, action)
                page.set_extra_http_headers({})
                with page.expect_response(
                    lambda r: r.request.method == "POST"
                ) as denied:
                    page.keyboard.press("Enter")
                self.assertEqual(denied.value.status, 403)
                notice = page.get_by_text("Form unavailable.", exact=False)
                expect(notice).to_be_focused()
                expect(notice).to_be_in_viewport()
                expect(title).to_have_value("Pending issue")
                self.assertNotIn("Stored issue", page.content())
                check_layout(page, mode)
                page.keyboard.press("Shift+Tab")
                expect(title).to_be_focused()
                page.keyboard.press("ControlOrMeta+a")
                page.keyboard.press("ArrowRight")
                page.keyboard.type(" revised")
                expect(title).to_have_value("Pending issue revised")
                page.set_extra_http_headers(headers)
                page.reload()
                expect(page.get_by_role("table")).to_contain_text("Stored issue")
                self.assertNotIn("Pending issue", page.content())
                page.close()

    def test_native_denial_offers_a_get_without_repeating_the_write(self):
        page = self.browser.new_page(viewport=VIEWPORT, java_script_enabled=False)
        credentials = {"Authorization": f"Bearer {self.ada}"}
        page.set_extra_http_headers(credentials)
        page.goto(self.url)
        presentation(page, "unstyled")
        title = page.get_by_role("textbox", name="Title")
        tab(page, title)
        page.keyboard.type("Unsaved issue")
        page.set_extra_http_headers({})
        writes = []
        page.on(
            "request", lambda r: writes.append(r.method) if r.method == "POST" else None
        )
        with page.expect_response(lambda r: r.request.method == "POST") as denied:
            page.keyboard.press("Enter")
        self.assertEqual(denied.value.status, 403)
        expect(
            page.get_by_role("heading", name="Access required", level=1)
        ).to_be_visible()
        presentation(page, "unstyled")
        self.assertNotIn("Unsaved issue", page.content())
        self.assertNotIn("Issue tracker", page.content())
        tab(page, page.get_by_role("link", name="Open this page again"))
        page.set_extra_http_headers(credentials)
        with page.expect_response(
            lambda r: r.request.is_navigation_request()
        ) as recovered:
            page.keyboard.press("Enter")
        self.assertEqual(
            (recovered.value.request.method, recovered.value.status), ("GET", 200)
        )
        expect(page.get_by_text("No entries yet.")).to_be_visible()
        self.assertEqual(writes, ["POST"])
