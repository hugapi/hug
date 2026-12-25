"""Ordinary keyboard navigation works with and without the enhancement."""

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


class PageNavigation(DevServerTests):
    def test_link_and_return(self):
        self.start_dev("""
import hug

@hug.page("/")
def checkout():
    return hug.column(hug.heading("Library"), hug.link("Return a tool", "/returns"))

@hug.page("/returns")
def returns():
    return hug.row(hug.link("Checkout", "/"), hug.link("A"*200, "/"))
""")
        for enabled in (True, False):
            with self.subTest(javascript=enabled):
                page = self.browser.new_page(
                    java_script_enabled=enabled, viewport={"width": 320, "height": 640}
                )
                page.goto(self.url)
                link = page.get_by_role("link", name="Return a tool")
                link.focus()
                page.keyboard.press("Enter")
                back = page.get_by_role("link", name="Checkout")
                expect(back).to_be_visible()
                self.assertTrue(
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                )
                back.focus()
                page.keyboard.press("Enter")
                expect(page.get_by_role("heading", name="Library")).to_be_visible()
                page.close()
