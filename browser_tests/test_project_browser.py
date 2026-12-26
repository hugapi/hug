"""Browse a nested project from source, then explicitly trust one selection."""

import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_library_browser import library_browser
else:
    from test_library_browser import library_browser


class WebProject(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = self.root / "parcel"
        package.mkdir()
        self.imports = package / "imports"
        self.calls = package / "calls"
        self.other = self.root / "unrelated"
        (package / "__init__.py").write_text(
            'from pathlib import Path\nPath(__file__).with_name("imports").touch()\n'
            "from .pricing import cost as quote, cost as routes\n"
        )
        self.source = package / "pricing.py"
        self.source.write_text('''
from pathlib import Path

def cost(weight: float):
    """Estimate a <parcel> fee."""
    with Path(__file__).with_name("calls").open("a") as file:
        file.write("x")
    return weight * 1.25

def double(value: int):
    return value * 2
''')
        (package / "routes.py").write_text("def lookup(name: str): return name\n")
        (self.root / "fees.py").write_text(
            'from pathlib import Path\nPath(__file__).with_name("unrelated").touch()\n'
            "def cost(weight: float): return 99\n"
            "def restricted(weight: float, *, _actor): return weight\n"
        )
        self.url = self.enterContext(library_browser(".", project=self.root))
        playwright = self.enterContext(sync_playwright())
        browser = self.enterContext(launch_browser(playwright))
        self.context = self.enterContext(
            browser.new_context(
                java_script_enabled=False, viewport={"width": 320, "height": 720}
            )
        )
        self.page = self.context.new_page()
        self.page.goto(self.url)

    def inert(self):
        for marker in (self.imports, self.calls, self.other):
            self.assertFalse(marker.exists(), marker.name)

    def follow(self, name):
        self.page.get_by_role("link", name=name, exact=True).press("Enter")

    def trust(self, action):
        with self.context.expect_page() as popup:
            self.page.get_by_role("button", name=action, exact=True).press("Enter")
        popup.value.wait_for_load_state()
        return popup.value

    def refused(self, action, status):
        with self.context.expect_event(
            "response", predicate=lambda response: response.request.method == "POST"
        ) as event:
            response = self.trust(action)
        self.assertEqual(event.value.status, status)
        response.close()
        self.inert()

    def test_breadcrumbs_search_and_alias_review(self):
        page = self.page
        expect(page.get_by_role("heading", name="Project")).to_be_visible()
        self.follow("fees")
        expect(page.get_by_text("Origin · fees.cost", exact=False)).to_have_count(1)
        protected = page.locator("details").filter(has_text="restricted(")
        expect(protected.locator("button")).to_have_count(0)
        self.follow("Project")
        self.follow("parcel")
        expect(page.get_by_role("button", name="Trust and open module")).to_have_count(
            0
        )
        collision = page.locator("details").filter(has_text="routes(")
        expect(collision).to_contain_text("A module has the same name")
        expect(collision.locator("button")).to_have_count(0)
        self.follow("parcel.pricing")
        crumb = page.get_by_role("navigation", name="Breadcrumb")
        expect(crumb).to_contain_text("Project / parcel / pricing")
        expect(
            page.get_by_text("Origin · parcel.pricing.cost", exact=False)
        ).to_have_count(1)
        self.follow("parcel")
        search = page.get_by_role("searchbox", name="Search this level")
        for term in ("weight", "parcel.pricing.cost", "<parcel>", "QuOtE"):
            search.fill(term)
            search.press("Enter")
            expect(page.locator("summary").filter(has_text="quote(")).to_be_visible()
        page.locator("summary").filter(has_text="quote(").press("Enter")
        expect(
            page.locator("details[open]").get_by_text(
                "Origin · parcel.pricing.cost", exact=False
            )
        ).to_be_visible()
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.inert()
        ready = self.trust("Trust and open form in a new tab")
        expect(ready.get_by_role("heading", name="Form ready")).to_be_visible()
        ready.get_by_role("link", name="Open the form").press("Enter")
        field = ready.get_by_label("Weight")
        expect(field).to_be_visible()
        self.assertTrue(self.imports.exists())
        self.assertFalse(self.calls.exists())
        field.fill("10")
        field.press("Enter")
        expect(ready.locator("#hug-result")).to_have_text("12.5")
        self.assertEqual(self.calls.read_text(), "x")
        self.assertFalse(self.other.exists())

    def test_ambiguous_files_and_ignored_directories(self):
        for name in ("build", "dist", "node_modules", "env"):
            directory = self.root / name
            directory.mkdir()
            (directory / "hidden.py").write_text("raise RuntimeError()\n")
        (self.root / "env/pyvenv.cfg").touch()
        (self.root / "both").mkdir()
        (self.root / "both/__init__.py").touch()
        (self.root / "both.py").touch()
        self.page.reload()
        expect(self.page.get_by_text("both · ambiguous", exact=False)).to_be_visible()
        for name in ("both", "build", "dist", "node_modules", "env"):
            expect(self.page.get_by_role("link", name=name, exact=True)).to_have_count(
                0
            )
        for name in ("both", "build.hidden", "env.hidden", "_private"):
            self.assertEqual(
                self.page.goto(self.url + "module/" + name).status, 404, name
            )
        self.inert()

    def test_stale_reexport_is_rejected_before_import_and_requires_new_review(self):
        self.follow("parcel")
        self.page.locator("summary").filter(has_text="quote(").press("Enter")
        self.source.write_text(self.source.read_text().replace("1.25", "2.50"))
        self.refused("Trust and open form in a new tab", 409)
        self.refused("Trust and open form in a new tab", 403)

    def test_module_launch(self):
        self.follow("parcel")
        self.follow("parcel.pricing")
        self.inert()
        ready = self.trust("Trust and open module")
        expect(ready.get_by_role("heading", name="Application ready")).to_be_visible()
        ready.get_by_role("link", name="Open the application").press("Enter")
        expect(ready.get_by_label("Weight")).to_be_visible()
        self.assertNotEqual(urlsplit(ready.url).port, urlsplit(self.url).port)
        self.assertFalse(self.calls.exists())
        ready.get_by_label("Weight").fill("10")
        ready.get_by_label("Weight").press("Enter")
        expect(ready.locator("[data-success] pre")).to_have_text("12.5")
        self.assertEqual(self.calls.read_text(), "x")
        self.assertFalse(self.other.exists())

    def test_unsupported_file_has_no_module_launch(self):
        (self.root / "private_input.py").write_text("""
from pathlib import Path
Path(__file__).with_name("unrelated").touch()

def report(title: str, *, _actor):
    return title
""")
        self.page.reload()
        self.follow("private_input")
        expect(
            self.page.get_by_text("No application to open here.", exact=False)
        ).to_be_visible()
        expect(self.page.locator("summary").filter(has_text="report(")).to_be_visible()
        expect(self.page.locator('form[method="post"]')).to_have_count(0)
        expect(self.page.get_by_text("hug web private_input.py")).to_have_count(0)
        self.inert()

    def test_page_with_no_public_exports_still_opens(self):
        (self.root / "welcome.py").write_text("""
import hug

__all__ = []

@hug.page("/")
def home():
    return hug.heading("Reading room")
""")
        self.page.reload()
        self.follow("welcome")
        expect(
            self.page.get_by_text("No matching public declarations.", exact=False)
        ).to_have_count(0)
        expect(self.page.locator('form[method="post"]')).to_have_count(1)
        ready = self.trust("Trust and open module")
        ready.get_by_role("link", name="Open the application").press("Enter")
        expect(ready.get_by_role("heading", name="Reading room")).to_be_visible()
        self.inert()

    def test_guarded_page_owns_plain_actions_even_when_reexported(self):
        (self.root / "desk.py").write_text("""
from pathlib import Path
import hug

__all__ = ["rename"]

def identify(request):
    if request.authorization != "Example librarian":
        raise PermissionError
    return "Ada"

def rename(title: str):
    Path(__file__).with_name("unrelated").touch()

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.form(rename)
""")
        (self.root / "alias.py").write_text("from desk import rename as edit\n")
        self.page.reload()
        for module, action in (("alias", "edit"), ("desk", "rename")):
            self.follow(module)
            details = self.page.locator("details").filter(has_text=action + "(")
            expect(details).to_contain_text("Use the authored page")
            expect(details.locator("form")).to_have_count(0)
            if module == "alias":
                expect(self.page.locator('form[method="post"]')).to_have_count(0)
                self.follow("Project")
        expect(self.page.locator('form[method="post"]')).to_have_count(1)
        self.inert()
        ready = self.trust("Trust and open module")
        link = ready.get_by_role("link", name="Open the application")
        expect(link).to_be_visible()
        self.assertEqual(ready.goto(link.get_attribute("href")).status, 403)
        expect(ready.locator("form")).to_have_count(0)
        self.inert()

    def test_stale_module_review(self):
        self.follow("parcel")
        self.follow("parcel.pricing")
        for path, change in (
            (self.source, "\n# new version\n"),
            (self.source.with_name("__init__.py"), "\n# new initializer\n"),
            (self.root / "hug.layout.toml", '[project]\nlayout = "stack"\n'),
            (self.source.with_suffix(".hug.toml"), '[cost]\ntitle = "Parcel"\n'),
        ):
            with self.subTest(path=path):
                with path.open("a", encoding="utf-8") as stream:
                    stream.write(change)
                self.refused("Trust and open module", 409)
                self.page.reload()
