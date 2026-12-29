"""Scoped HTML styles preserve keyboard form use without CSS or JavaScript."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import ui_server
    from .test_unstyled import presentation
else:
    from test_shipping import ui_server
    from test_unstyled import presentation


class SemanticWebsite(unittest.TestCase):
    def test_customized_and_unstyled_form(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text(
                """import hug

hug.site()


def double(value: int):
    return value * 2


@hug.page("/")
def home():
    return hug.column(hug.heading("Welcome"), hug.text("One number"), hug.form(double))
""",
                encoding="utf-8",
            )
            (root / "app.hug.toml").write_text(
                """[_html]
version = 1
css = 'h1 {color: #245c90; font-family: serif} .column {gap: 2rem}'
""",
                encoding="utf-8",
            )
            with (
                ui_server(root, target="app.py") as url,
                sync_playwright() as driver,
                launch_browser(driver) as browser,
            ):
                for styled in (True, False):
                    with self.subTest(styled=styled):
                        page = browser.new_page(
                            java_script_enabled=False,
                            viewport={"width": 320, "height": 568},
                        )
                        loads = []

                        def inspect(route, _request, *, loads=loads):
                            if route.request.url.startswith(url):
                                route.continue_()
                            else:
                                loads.append(route.request.resource_type)
                                route.abort()

                        page.route("**/*", inspect)
                        page.goto(url)
                        if not styled:
                            presentation(page, "unstyled")
                        title = page.get_by_role("heading", name="Welcome")
                        expect(title).to_be_visible()
                        self.assertEqual(
                            page.locator("main h1 + p").inner_text(), "One number"
                        )
                        if styled:
                            expect(title).to_have_css("color", "rgb(36, 92, 144)")
                            expect(page.locator("main .column")).to_have_css(
                                "gap", "32px"
                            )
                        else:
                            expect(page.locator("main .column")).to_have_css(
                                "display", "block"
                            )
                        page.keyboard.press("Tab")
                        expect(
                            page.get_by_role("textbox", name="Value")
                        ).to_be_focused()
                        page.keyboard.type("21")
                        page.keyboard.press("Enter")
                        expect(page.locator("form pre")).to_have_text("42")
                        if not styled:
                            presentation(page, "unstyled")
                            expect(page.locator("form pre")).to_be_visible()
                        self.assertEqual(loads, [])
                        page.close()
