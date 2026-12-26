"""A composed image loads locally, remains accessible and never traps focus."""

from base64 import b64decode

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


# Reuse the two-by-two PNG in examples/image_tool/file.py.
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNg+M/EwAAABAgBAveh/HQAAAAASUVORK5CYII="
)

APP = """
from pathlib import Path
import hug

Path("public").mkdir(exist_ok=True)
hug.assets("/assets", directory="public")

def locate(item: str):
    return f"Use the return slot for {item}"

@hug.page("/")
def library():
    return hug.column(
        hug.heading("Library"),
        hug.row(
            hug.image("/assets/desk.png", alt="Return slot beside the café"),
            hug.image("/assets/line.png", alt=""),
        ),
        hug.form(locate, button="Locate", focus_on_success="item"),
    )

@hug.page("/hours")
def hours():
    return hug.heading("Opening hours")

@hug.page("/directions")
def directions():
    return hug.column(
        hug.image("/assets/desk.png", alt="Book drop"),
        hug.link("Opening hours", "/hours"),
    )
"""


class PageImages(DevServerTests):
    def setUp(self):
        self.start_dev(APP)
        self.photo = self.root / "public" / "desk.png"
        self.photo.write_bytes(PNG)
        (self.root / "public" / "line.png").write_bytes(PNG)

    def open_library(self, scripts):
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 640}
        )
        page.set_default_timeout(5000)
        responses = []
        page.on("response", lambda r: responses.append((r.url, r.status)))
        response = page.goto(self.url)
        self.assertEqual(response.status, 200)
        policy = response.headers["content-security-policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("img-src 'self'", policy)
        expect(page.get_by_role("img")).to_have_count(1)
        image = page.get_by_role("img", name="Return slot beside the café")
        expect(image).to_have_attribute("src", "/assets/desk.png")
        decoration = page.locator('img[src="/assets/line.png"]')
        expect(decoration).to_have_attribute("alt", "")
        self.assertEqual(decoration.evaluate("img => img.naturalWidth"), 2)
        self.assertIn((self.url + "assets/line.png", 200), responses)
        return page, image, responses

    def test_display_only_image_keeps_styles_and_keyboard_navigation(self):
        page = self.browser.new_page()
        page.set_default_timeout(5000)
        response = page.goto(self.url + "directions")
        self.assertEqual(response.status, 200)
        policy = response.headers["content-security-policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("img-src 'self'", policy)
        self.assertIn("style-src 'nonce-", policy)
        self.assertNotIn("script-src", policy)
        self.assertNotIn("connect-src", policy)
        self.assertIsNone(response.header_value("set-cookie"))
        expect(page.locator("script")).to_have_count(0)
        image = page.get_by_role("img", name="Book drop")
        expect(image).to_have_css("display", "block")
        self.assertEqual(image.evaluate("img => img.naturalWidth"), 2)
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name="Opening hours")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name="Opening hours")).to_be_visible()
        self.assertEqual(page.context.cookies(), [])
        page.close()

    def test_narrow_page_image_and_keyboard_submission(self):
        for scripts in (False, True):
            with self.subTest(scripts=scripts):
                page, image, responses = self.open_library(scripts)
                self.assertIn((self.url + "assets/desk.png", 200), responses)
                self.assertEqual(image.evaluate("img => img.naturalWidth"), 2)
                # Exercise CSS clamping without storing a large binary fixture.
                image.evaluate("img => img.width = 960")
                self.assertLessEqual(
                    page.evaluate("document.documentElement.scrollWidth"), 320
                )
                item = page.get_by_role("textbox", name="Item")
                page.keyboard.press("Tab")
                expect(item).to_be_focused()
                page.keyboard.type("books")
                page.keyboard.press("Tab")
                expect(page.get_by_role("button", name="Locate")).to_be_focused()
                page.keyboard.press("Enter")
                expect(
                    page.get_by_text("Use the return slot for books")
                ).to_be_visible()
                expect(item).to_be_focused()
                expect(image).to_be_visible()
                self.assertEqual(image.evaluate("img => img.naturalWidth"), 2)
                hours = page.goto(self.url + "hours")
                self.assertNotIn("img-src", hours.headers["content-security-policy"])
                page.close()

    def test_missing_file_keeps_the_accessible_name_and_form(self):
        self.photo.unlink()
        for scripts in (False, True):
            with self.subTest(scripts=scripts):
                page, image, responses = self.open_library(scripts)
                self.assertIn((self.url + "assets/desk.png", 404), responses)
                self.assertEqual(image.evaluate("img => img.naturalWidth"), 0)
                expect(image).to_have_accessible_name("Return slot beside the café")
                page.keyboard.press("Tab")
                expect(page.get_by_role("textbox", name="Item")).to_be_focused()
                page.close()
