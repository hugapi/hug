"""Navigation and theme behavior in the installed worker at phone width."""

from playwright.sync_api import expect

from dev_server import DevServerTests

APP = """
import hug

hug.site(
    navigation=[("Home", "/"), ("Archive", "/archive")],
    accent="#245c90", font="serif-headings", spacing="spacious",
)

def search(query: str):
    return query

@hug.page("/")
def home():
    return hug.column(hug.heading("Search the journal"), hug.form(search))

@hug.page("/archive")
def archive():
    return hug.column(hug.heading("Archived entries"), hug.text("No entries yet."))
"""


class SiteBrowserTests(DevServerTests):
    def test_keyboard_navigation_and_theme_on_narrow_screens(self):
        self.start_dev(APP)
        for scripts in (False, True):
            with self.subTest(scripts=scripts):
                page = self.browser.new_page(
                    java_script_enabled=scripts, viewport={"width": 320, "height": 640}
                )
                self.addCleanup(page.close)
                page.goto(self.url)
                nav = page.get_by_role("navigation", name="Main")
                home = nav.get_by_role("link", name="Home")
                archive = nav.get_by_role("link", name="Archive")
                expect(home).to_have_attribute("aria-current", "page")
                expect(archive).not_to_have_attribute("aria-current", "page")
                accent = "rgb(36, 92, 144)"
                expect(archive).to_have_css("color", accent)
                expect(page.get_by_role("button")).to_have_css(
                    "background-color", accent
                )
                expect(page.locator(".column")).to_have_css("row-gap", "32px")
                expect(page.locator("h1")).to_have_css(
                    "font-family", "ui-serif, Georgia, serif"
                )
                expect(home).not_to_have_css("font-family", "ui-serif, Georgia, serif")
                self.assertTrue(
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                )
                page.keyboard.press("Tab")
                expect(home).to_be_focused()
                page.keyboard.press("Tab")
                expect(archive).to_be_focused()
                expect(archive).to_have_css("outline-style", "solid")
                page.keyboard.press("Enter")
                page.wait_for_url("**/archive")
                expect(
                    page.get_by_role("heading", name="Archived entries")
                ).to_be_visible()
                expect(archive).to_have_attribute("aria-current", "page")
                expect(home).not_to_have_attribute("aria-current", "page")
                expect(home).to_have_css("color", accent)
                self.assertTrue(
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                )
