"""Exercise the shipped API explorer on loopback, including explicit consent."""

from playwright.sync_api import expect

from dev_server import DevServerTests

APP = '''
import hug

app = hug.Group(title="Warehouse", version="2.0")

@app.put("/items/{item}", tags=["Stock"], status=201)
@hug.example(item=7, count=3)
def store(item: int, count: int) -> int:
    """Inventory </script><script>document.title = 'unsafe'</script>"""
    return count

hug.mount(app)
'''


class ApplicationDocs(DevServerTests):
    def test_examples_are_inert_until_keyboard_submission(self):
        self.start_dev(APP)
        page = self.browser.new_page(viewport={"width": 360, "height": 740})
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: requests.append(req.url))
        base = self.url.rstrip("/")
        page.goto(base + "/redoc")
        expect(page.get_by_role("heading", name="Warehouse")).to_be_visible()
        expect(page.get_by_role("button", name="Send request")).to_have_count(0)
        page.goto(base + "/docs")
        expect(page).to_have_title("Warehouse · API reference")
        page.get_by_label("Filter operations").fill("stock")
        page.locator("#operations > details > summary").press("Enter")
        expect(page.get_by_label("path · item")).to_have_value("7")
        body = page.get_by_label("JSON body")
        expect(body).to_have_value('{\n  "count": 3\n}')
        body.fill('{"count": 9}')
        page.get_by_text("cURL and Python", exact=False).press("Enter")
        expect(page.get_by_text("curl -i", exact=False)).to_contain_text(
            "httpx.request"
        )
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.assertEqual(requests, [base + "/redoc", base + "/docs"])
        page.get_by_role("button", name="Send request").press("Enter")
        expect(page.get_by_role("status")).to_contain_text("HTTP 201")
        self.assertEqual(requests[2:], [base + "/items/7"])
        body.fill('{"count":"invalid"}')
        page.get_by_role("button", name="Send request").press("Enter")
        expect(page.get_by_role("status")).to_contain_text("HTTP 400")
        self.assertEqual(requests[2:], [base + "/items/7"] * 2)
        self.assertEqual(errors, [])
