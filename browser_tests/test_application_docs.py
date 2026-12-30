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
    def test_swagger_navigation(self):
        self.start_dev(APP)
        page = self.browser.new_page()
        requests, errors = [], []
        page.on("request", lambda req: requests.append(req.url))
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        base = self.url.rstrip("/")
        for path, status in (("/", 200), ("/nothing-here", 404)):
            response = page.goto(base + path)
            self.assertEqual(response.status, status)
            expect(page.locator(".swagger-ui .info")).to_contain_text("Warehouse")
            expect(page.locator(".opblock-summary-path")).to_contain_text(
                "/items/{item}"
            )
            page.locator(".opblock-summary-control").press("Enter")
            expect(page.get_by_role("button", name="Try it out")).to_be_visible()
            self.assertIn("Swagger UI", page.title())
        assets = base + "/_hug/swagger-ui/5.36.0/"
        self.assertIn(assets + "bundle.js", requests)
        self.assertIn(assets + "style.css", requests)
        self.assertEqual(
            [url for url in requests if not url.startswith(assets)],
            [base + "/", base + "/nothing-here"],
        )
        self.assertEqual(errors, [])

    def test_swagger_execute(self):
        self.start_dev(
            'import hug\n@hug.get("/ping")\ndef ping() -> str: return "pong"\n'
        )
        page = self.browser.new_page()
        page.goto(self.url)
        page.locator(".opblock-summary-control").press("Enter")
        page.get_by_role("button", name="Try it out").click()
        page.get_by_role("button", name="Execute", exact=True).click()
        expect(page.locator(".live-responses-table")).to_contain_text("pong")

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
        page.locator("#operations > details > summary").press("Enter")
        expect(page.get_by_text("JSON · integer · required")).to_be_visible()
        expect(page.get_by_text("201 · Function result")).to_be_visible()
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

    def test_declared_auth_stays_out_of_snippets_and_large_responses_are_bounded(self):
        self.start_dev("""
import hug
app = hug.Group()
def actor(request):
    if request.authorization != "Bearer demo":
        raise PermissionError
    return "ok"

@app.get("/report", security={"Team": {"type": "http", "scheme": "bearer"}},
         provide={"_actor": actor})
def report(*, _actor) -> str:
    return "Report " + "a" * 70000 + "end-of-report"

hug.mount(app)
""")
        page = self.browser.new_page()
        page.goto(self.url.rstrip("/") + "/docs")
        page.locator("#operations > details > summary").press("Enter")
        send = page.get_by_role("button", name="Send request")
        result = page.get_by_role("status")
        send.press("Enter")
        expect(result).to_contain_text("HTTP 403")
        page.get_by_label("Team · Authorization").fill("Bearer demo")
        page.get_by_text("cURL and Python", exact=False).press("Enter")
        preview = page.get_by_text("curl -i", exact=False)
        expect(preview).to_contain_text("REPLACE_ME")
        expect(preview).not_to_contain_text("Bearer demo")
        send.press("Enter")
        expect(result).to_contain_text("HTTP 200")
        expect(result).to_contain_text("preview limit reached")
        expect(result).not_to_contain_text("end-of-report")

    def test_whole_body_model_list_preserves_explicit_null_example(self):
        try:
            import pydantic
        except ModuleNotFoundError:
            self.skipTest("needs pydantic>=2.12,<3")
        if (
            not pydantic.VERSION.startswith("2.")
            or int(pydantic.VERSION.split(".")[1]) < 12
        ):
            self.skipTest("needs pydantic>=2.12,<3")
        self.start_dev("""
import hug
from pydantic import BaseModel

class Line(BaseModel):
    units: int

app = hug.Group()

@app.patch("/rows", inputs={"lines": ("body", "")})
@hug.example(lines=None)
def rows(lines: list[Line] | None) -> int:
    return sum(line.units for line in lines or [])

hug.mount(app)
""")
        page = self.browser.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(self.url.rstrip("/") + "/docs")
        page.locator("#operations > details > summary").press("Enter")
        body = page.get_by_label("JSON body")
        expect(body).to_have_value("null")
        body.fill('[{"units": 27}]')
        page.get_by_role("button", name="Send request").press("Enter")
        expect(page.get_by_role("status")).to_contain_text("HTTP 200")
        expect(page.get_by_role("status")).to_contain_text("27")
        self.assertEqual(errors, [])
