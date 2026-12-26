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
        self.assertEqual(event.value.headers["cache-control"], "no-store")
        self.assertIn(
            "default-src 'none'", event.value.headers["content-security-policy"]
        )
        heading = {403: "Review unavailable", 409: "Review required"}[status]
        expect(response).to_have_title(heading)
        expect(response.get_by_role("heading", name=heading)).to_be_visible()
        expect(response.locator("form")).to_have_count(0)
        for token in self.page.locator('input[name="review"]').all():
            self.assertNotIn(token.input_value(), response.content())
        module = status == 409 and action == "Trust and open module"
        name = "Review the module" if module else "Return to the project"
        response.keyboard.press("Tab")
        expect(response.get_by_role("link", name=name)).to_be_focused()
        response.keyboard.press("Enter")
        expect(response).to_have_url(self.page.url if module else self.url)
        response.close()
        self.inert()

    def test_machine_and_foreign_denials_stay_plain(self):
        self.follow("parcel")
        self.follow("parcel.pricing")
        token = self.page.locator(
            'form[method="post"] input[name="review"]'
        ).first.input_value()
        for headers, value in (
            ({"Origin": "https://example.org", "Accept": "text/html"}, token),
            (
                {"Origin": self.url.rstrip("/"), "Accept": "application/json"},
                "unused-review",
            ),
        ):
            reply = self.context.request.post(
                self.url + "open", headers=headers, form={"review": value}
            )
            self.assertEqual(reply.status, 403)
            self.assertTrue(reply.headers["content-type"].startswith("text/plain"))
            self.assertNotIn(value, reply.text())
        # The foreign request didn't consume this review.
        self.source.write_text(self.source.read_text() + "\n# changed\n")
        reply = self.context.request.post(
            self.url + "open",
            headers={"Origin": self.url.rstrip("/")},
            form={"review": token},
        )
        self.assertEqual(reply.status, 409)
        self.assertTrue(reply.headers["content-type"].startswith("text/plain"))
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

    def test_project_search_reviews_colliding_definitions_without_import(self):
        page = self.page
        actions = []
        self.context.on("request", lambda r: actions.append(r.method))
        self.follow("parcel")
        query = page.get_by_role("searchbox", name="Search this level")
        query.fill("weight")
        page.get_by_role("button", name="Search project").press("Enter")
        expect(page.get_by_role("heading", name="Project search")).to_be_visible()
        expect(page.locator("article")).to_have_count(3)
        expect(page.get_by_role("link", name="fees.restricted")).to_be_visible()
        self.assertNotIn("_actor", page.content())
        expect(page.get_by_role("link", name="fees.cost")).to_be_visible()
        expect(page.get_by_role("link", name="parcel.pricing.cost")).to_be_visible()
        expect(page.locator('form[method="post"], input[name="review"]')).to_have_count(
            0
        )
        expect(page.locator("article parcel")).to_have_count(0)
        expect(page.get_by_text("Estimate a <parcel> fee.")).to_be_visible()
        query = page.get_by_role("searchbox", name="Find a function")
        query.fill("parcel/pricing.py")
        query.press("Enter")
        expect(page.get_by_role("link", name="parcel.pricing.double")).to_be_visible()
        query.fill("<parcel>")
        query.press("Enter")
        expect(page.locator("article")).to_have_count(1)
        page.get_by_role("link", name="parcel.pricing.cost").press("Enter")
        expect(page).to_have_url(self.url + "module/parcel.pricing?function=cost")
        expect(page.get_by_role("button", name="Trust and open module")).to_be_visible()
        self.assertNotIn("POST", actions)
        self.inert()

    def test_local_interface_filter_combines_search_without_changing_trust(self):
        (self.root / "desk.py").write_text("""
import hug
from pathlib import Path
Path(__file__).with_name("unrelated").touch()

@hug.get("/canary-read")
@hug.post("/canary-save", provide={"_actor": canary_provider})
def books(title: str, *, _actor): pass

@hug.post("/canary-delete")
def remove(title: str): pass

@hug.stream("/canary-events")
def events(): pass

@hug.page("/")
def index(): pass

@hug.ui("/canary-ui")
def tool(): pass

@hug.cli("canary-command")
def command(): pass

def ordinary(): pass
copy = books
""")
        (self.root / "proxy.py").write_text("from desk import books as listings\n")
        page = self.page
        methods = []
        self.context.on("request", lambda r: methods.append(r.method))
        page.reload()
        self.follow("desk")
        query = page.get_by_role("searchbox", name="Search this level")
        picker = page.get_by_role("combobox", name="Local interface")
        expect(picker.locator("option")).to_have_text(
            ["All", "GET", "POST", "Stream", "Page", "UI", "CLI"]
        )
        items = page.locator("article summary")
        expect(items.filter(has_text="books(")).to_contain_text("GET · POST")
        expect(items.filter(has_text="copy(")).not_to_contain_text("GET")
        self.assertNotIn("canary", page.content())
        self.assertNotIn("_actor", page.content())
        query.press("Tab")
        expect(picker).to_be_focused()
        page.keyboard.press("ArrowDown")
        expect(picker).to_have_value("get")
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Search", exact=True)).to_be_focused()
        page.keyboard.press("Enter")
        expect(items).to_have_count(1)
        expect(items).to_contain_text("books(")
        for key, names in (
            ("post", ["books", "remove"]),
            ("stream", ["events"]),
            ("page", ["index"]),
            ("ui", ["tool"]),
            ("cli", ["command"]),
        ):
            picker.select_option(key)
            query.press("Enter")
            expect(picker).to_have_value(key)
            expect(items).to_contain_text([f"{name}(" for name in names])
            expect(items).to_have_count(len(names))
            expect(page.locator("article form")).to_have_count(0)
            expect(
                page.get_by_role("button", name="Trust and open module")
            ).to_have_count(1)
        picker.select_option("post")
        query.fill("remove")
        query.press("Enter")
        expect(items).to_have_count(1)
        expect(items).to_contain_text("remove(")
        expect(picker).to_have_value("post")
        query.fill("ordinary")
        query.press("Enter")
        expect(page.get_by_text("No matching functions.", exact=False)).to_be_visible()
        page.get_by_role("button", name="Search project").press("Enter")
        expect(page.get_by_role("link", name="desk.ordinary")).to_be_visible()
        self.follow("Return to the project")
        self.follow("proxy")
        expect(picker).to_have_count(0)
        expect(items).not_to_contain_text("GET")
        expect(page.locator("article form")).to_have_count(0)
        self.assertNotIn("POST", methods)
        self.inert()

    def test_removed_interface_does_not_silently_show_other_tools(self):
        page = self.page
        methods = []
        self.context.on("request", lambda request: methods.append(request.method))
        source = self.root / "fees.py"
        marker = (
            'from pathlib import Path\nPath(__file__).with_name("unrelated").touch()\n'
        )
        source.write_text(marker + "import hug\n@hug.post('/save')\ndef save(): pass\n")
        self.follow("fees")
        picker = page.get_by_role("combobox", name="Local interface")
        picker.select_option("post")
        page.get_by_role("button", name="Search", exact=True).press("Enter")
        expect(picker).to_have_value("post")
        expect(page.locator("article")).to_contain_text("save(")
        self.assertIn("surface=post", page.url)

        for declaration in (
            "import hug\n@hug.get('/latest')\ndef latest(): pass\n",
            "def latest(value: int): return value\n",
        ):
            source.write_text(marker + declaration)
            page.reload()
            expect(
                page.get_by_text("This interface is no longer available.")
            ).to_be_visible()
            expect(page.locator("article, form")).to_have_count(0)
            self.inert()
        page.goto(page.url.replace("surface=post", "surface=unknown-canary"))
        self.assertNotIn("unknown-canary", page.content())
        expect(page.locator("article, form")).to_have_count(0)
        self.follow("Review the module again")
        expect(page.locator("article")).to_contain_text("latest(")
        self.assertNotIn("POST", methods)
        self.inert()

    def test_project_search_opens_exact_late_hit_and_rechecks_source(self):
        page = self.page
        earlier = "".join(
            f"def a_report_{index}(value: int): return value\n" for index in range(100)
        )
        self.source.write_text(
            earlier
            + 'def report(value: int):\n    """Daily summary."""\n    return value\n'
        )
        page.get_by_role("searchbox", name="Search this level").fill("Daily summary")
        page.get_by_role("button", name="Search project").press("Enter")
        page.get_by_role("link", name="parcel.pricing.report").press("Enter")
        expect(page.locator("article details[open] summary")).to_have_text(
            "report(value: int)"
        )
        expect(page.get_by_text("Daily summary.")).to_be_visible()
        expect(page.locator("article")).to_have_count(100)
        self.source.write_text(earlier)
        page.reload()
        expect(
            page.get_by_text("This search result changed.", exact=False)
        ).to_be_visible()
        expect(page.locator('form[method="post"], input[name="review"]')).to_have_count(
            0
        )
        self.follow("Review the module again")
        expect(page.locator("article details[open]")).to_have_count(0)
        self.inert()

    def test_project_search_reports_limits_and_does_not_search_on_blank(self):
        (self.root / "many.py").write_text(
            "".join(
                f"def select_{index}(argument: int): return argument\n"
                for index in range(101)
            )
        )
        (self.root / "broken.py").write_text("def broken(:\n")
        self.page.get_by_role("button", name="Search project").press("Enter")
        expect(self.page.locator("article")).to_have_count(0)
        query = self.page.get_by_role("searchbox", name="Find a function")
        query.fill("argument")
        query.press("Enter")
        expect(self.page.locator("article")).to_have_count(100)
        expect(
            self.page.get_by_text("Showing the first 100 matches.", exact=False)
        ).to_be_visible()
        expect(self.page.get_by_text("Files skipped: 1.")).to_be_visible()
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.inert()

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

    def test_excluded_packages_cannot_supply_reexports_or_search_results(self):
        excluded = '''
from pathlib import Path
Path(__file__).with_name("imported").touch()

def measure(internal_dimension: int):
    """Generated workflow canary."""
    return internal_dimension
'''
        for name in ("build", "tools/env"):
            directory = self.root / name
            directory.mkdir(parents=True)
            (directory / "__init__.py").touch()
            (directory / "hidden.py").write_text(excluded)
        (self.root / "tools/env/pyvenv.cfg").touch()
        (self.root / "bridge.py").write_text(
            "from tools.env.hidden import measure as converted\n"
        )
        (self.root / "public.py").write_text(
            "from build.hidden import measure as generated\n"
            "from bridge import converted as environment\n"
            "from fees import cost as estimate\n"
        )
        page = self.page
        page.reload()
        self.follow("public")
        expect(page.locator("article details summary")).to_have_text(
            ["estimate(weight: float)"]
        )
        self.assertNotIn("internal_dimension", page.content())
        self.assertNotIn("Generated workflow canary", page.content())
        page.get_by_role("searchbox", name="Search this level").fill(
            "internal_dimension"
        )
        page.get_by_role("button", name="Search project").press("Enter")
        expect(page.get_by_text("No matching public functions.")).to_be_visible()
        for module in ("build.hidden", "tools.env.hidden"):
            self.assertEqual(page.goto(self.url + "module/" + module).status, 404)
        self.assertFalse(list(self.root.rglob("imported")))
        self.inert()

    def test_search_and_focus_follow_a_local_alias_in_literal_exports(self):
        source = self.root / "rates.py"
        source.write_text(
            'from pathlib import Path\nPath(__file__).with_name("unrelated").touch()\n'
            "def calculate_rate(distance: int): return 2 * distance\n"
            "delivery = calculate_rate\n"
            '__all__ = ["delivery"]\n'
        )
        page = self.page
        page.get_by_role("searchbox", name="Search this level").fill("calculate_rate")
        page.get_by_role("button", name="Search project").press("Enter")
        expect(page.get_by_text("No matching public functions.")).to_be_visible()
        search = page.get_by_role("searchbox", name="Find a function")
        search.fill("rates.delivery")
        search.press("Enter")
        expect(page.locator("article")).to_have_count(1)
        page.get_by_role("link", name="rates.delivery").press("Enter")
        expect(page).to_have_url(self.url + "module/rates?function=delivery")
        expect(page.locator("article details[open] summary")).to_have_text(
            "delivery(distance: int)"
        )
        source.write_text(
            source.read_text().replace('["delivery"]', '["calculate_rate"]')
        )
        page.reload()
        expect(
            page.get_by_text("This search result changed.", exact=False)
        ).to_be_visible()
        expect(page.locator('form[method="post"], input[name="review"]')).to_have_count(
            0
        )
        self.inert()

    def test_trust_only_the_exported_alias_then_submit_once(self):
        (self.root / "rates.py").write_text("""
from pathlib import Path
def calculate_rate(distance: int):
    with Path(__file__).with_name("events").open("a") as log:
        log.write("called")
    return 2 * distance
delivery = calculate_rate
__all__ = ["delivery"]
""")
        events = self.root / "events"
        self.page.goto(self.url + "module/rates?function=delivery")
        ready = self.trust("Trust and open form in a new tab")
        ready.get_by_role("link", name="Open the form").press("Enter")
        field = ready.get_by_label("Distance")
        field.fill("9")
        self.assertFalse(events.exists())
        field.press("Enter")
        expect(ready.locator("#hug-result")).to_have_text("18")
        self.assertEqual(events.read_text(), "called")
        self.inert()

    def test_stale_reexport_is_rejected_before_import_and_requires_new_review(self):
        self.follow("parcel")
        self.page.locator("summary").filter(has_text="quote(").press("Enter")
        self.source.write_text(self.source.read_text().replace("1.25", "2.50"))
        self.refused("Trust and open form in a new tab", 409)
        self.refused("Trust and open form in a new tab", 403)

    def test_review_rechecks_reexport_after_its_origin_becomes_excluded(self):
        (self.root / "front.py").write_text(
            "from parcel.pricing import cost as shipping\n"
        )
        self.page.reload()
        self.follow("front")
        self.page.locator("summary").filter(has_text="shipping(").press("Enter")
        (self.root / "parcel/pyvenv.cfg").touch()
        self.refused("Trust and open form in a new tab", 409)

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

    def test_review_shows_the_tools_and_groups_that_will_open(self):
        with self.source.open("a") as stream:
            stream.write("""
def triple(value: int): return 3 * value
def archived(value: int): return value
def unfinished(value: int): raise NotImplementedError
""")
        settings = self.root / "hug.layout.toml"
        layout = """[modules."parcel/pricing.py"]
layout = "stack"
order = ["parcel/pricing.py:double"]
hidden = ["parcel/pricing.py:archived"]
groups = { "parcel/pricing.py:double" = "Rates", "parcel/pricing.py:triple" = "Rates" }
"""
        settings.write_text(layout)
        self.follow("parcel")
        self.follow("parcel.pricing")
        tools = self.page.get_by_role("region", name="Tools that will open")
        expect(tools).to_contain_text("Set by hug.layout.toml to stack.")
        expect(tools.get_by_role("heading", level=3)).to_have_text(
            ["Rates", "Other tools"]
        )
        expect(tools.get_by_role("listitem")).to_have_text(["double", "triple", "cost"])
        expect(tools).to_contain_text("omits hidden tools")
        settings.write_text(layout.replace("Rates", "Quotes <new>"))
        self.refused("Trust and open module", 409)
        self.page.reload()
        expect(tools.get_by_role("heading", level=3)).to_have_text(
            ["Quotes <new>", "Other tools"]
        )
        expect(tools.locator("new")).to_have_count(0)
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.inert()
        ready = self.trust("Trust and open module")
        ready.get_by_role("link", name="Open the application").press("Enter")
        expect(ready.get_by_role("form")).to_have_count(3)
        self.assertEqual(
            ready.locator("form").evaluate_all(
                "forms => forms.map(f => f.dataset.hugForm)"
            ),
            tools.get_by_role("listitem").all_text_contents(),
        )
        expect(ready.locator(".column > h2")).to_have_text(
            ["Quotes <new>", "Other tools"]
        )
        self.assertFalse(self.calls.exists())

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
            self.page.get_by_text("This module opens its authored page.")
        ).to_be_visible()
        expect(
            self.page.get_by_role("region", name="Tools that will open")
        ).to_have_count(0)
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

    def test_module_review_includes_visible_reexports(self):
        (self.root / "front.py").write_text(
            "from fees import cost as shipping\ndef double(value: int): return value * 2\n",
            encoding="utf-8",
        )
        self.page.reload()
        self.follow("front")
        expect(
            self.page.locator("summary").filter(has_text="shipping(")
        ).to_be_visible()
        with (self.root / "fees.py").open("a", encoding="utf-8") as source:
            source.write("\n# changed after review\n")
        self.refused("Trust and open module", 409)

    def test_registered_private_action_does_not_offer_an_implicit_helper(self):
        (self.root / "staff.py").write_text(
            'import hug\nfrom pathlib import Path\nPath("unrelated").touch()\n'
            '@hug.get("/staff")\ndef _read(): return "private"\n'
            "def cost(weight: float): return weight\n",
            encoding="utf-8",
        )
        self.page.reload()
        self.follow("staff")
        expect(self.page.locator('form[method="post"]')).to_have_count(0)
        expect(self.page.locator("summary").filter(has_text="cost(")).to_be_visible()
        self.assertNotIn("_read", self.page.content())
        self.inert()
