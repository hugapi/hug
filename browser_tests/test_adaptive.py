"""HOPE 329. Start an ordinary Python file and keep each form's state."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_library_browser import library_browser
else:
    from test_library_browser import library_browser

SOURCE = '''def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)


def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2
'''
WIDE = {"width": 1280, "height": 800}
NARROW = {"width": 320, "height": 640}


class AdaptiveApplication(unittest.TestCase):
    def start(self, *, extra="", settings=None, presentation=None, scripts=True):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = folder / "file.py"
        source.write_bytes((SOURCE + extra).encode())
        self.addCleanup(
            lambda: self.assertEqual(source.read_bytes(), (SOURCE + extra).encode())
        )
        if settings:
            (folder / "hug.layout.toml").write_text(settings, encoding="utf-8")
        if presentation:
            (folder / "file.hug.toml").write_text(presentation, encoding="utf-8")
        self.url = self.enterContext(library_browser(".", project=folder))
        playwright = self.enterContext(sync_playwright())
        self.browser = self.enterContext(launch_browser(playwright))
        page = self.browser.new_page(viewport=WIDE, java_script_enabled=scripts)
        self.posts = []
        page.on(
            "request",
            lambda r: self.posts.append(r.url) if r.method == "POST" else None,
        )
        page.goto(self.url)
        return page

    def narrow(self, page):
        page.set_viewport_size(NARROW)
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )

    def check_long_summary(self, layout, settings=None):
        summary = " ".join(["Include both the box and its contents in the weight."] * 7)
        page = self.start(
            extra=f'''
def estimate(weight_kg: float, distance: int):
    """{summary}"""
    return weight_kg * distance
''',
            settings=settings,
        )
        expect(page.locator(".hug-adaptive")).to_have_attribute("data-layout", layout)
        expect(page.get_by_text(summary, exact=True)).to_be_visible()
        shipping, add, estimate = page.get_by_role("form").all()
        first = add.get_by_label("Number1")
        distance = estimate.get_by_label("Distance")
        first.fill("12")
        distance.fill("75")
        for viewport in (NARROW, WIDE):
            if viewport == NARROW:
                self.narrow(page)
            else:
                page.set_viewport_size(viewport)
            self.assertEqual(
                shipping.bounding_box()["x"] == add.bounding_box()["x"],
                viewport == NARROW or layout == "stack",
            )
            expect(distance).to_be_focused()
            expect(distance).to_have_value("75")
            expect(first).to_have_value("12")
        self.assertEqual(self.posts, [])

    def test_long_summary_stacks_compact_forms(self):
        self.check_long_summary("stack")

    def test_explicit_grid_overrides_long_summary(self):
        self.check_long_summary("grid", '[project]\nlayout = "grid"\n')

    def test_shipping_and_sum_reflow_without_losing_results_drafts_or_errors(self):
        page = self.start()
        shipping = page.get_by_role("form", name="Calculate Shipping")
        add = page.get_by_role("form", name="Sum")
        for form in (shipping, add):
            expect(form).to_be_in_viewport()
        self.assertNotEqual(shipping.bounding_box()["x"], add.bounding_box()["x"])
        weight = shipping.get_by_label("Weight")
        first, second = add.get_by_label("Number1"), add.get_by_label("Number2")
        quote = shipping.locator("[data-success] pre")
        total = add.locator("[data-success] pre")
        weight.fill("10")
        first.fill("12")
        shipping.get_by_role("button").click()
        expect(quote).to_have_text("12.5")
        expect(first).to_have_value("12")
        second.fill("8")
        second.press("Enter")
        expect(total).to_have_text("20")
        expect(quote).to_have_text("12.5")
        expect(weight).to_have_value("10")
        weight.focus()
        self.narrow(page)
        expect(weight).to_be_focused()
        self.assertEqual(shipping.bounding_box()["x"], add.bounding_box()["x"])
        shipping.get_by_label("International").check()
        shipping.get_by_role("button").click()
        expect(quote).to_have_text("45.0")
        expect(total).to_have_text("20")
        expect(first).to_have_value("12")
        expect(second).to_have_value("8")
        second.fill("eight")
        second.press("Enter")
        expect(second).to_have_attribute("aria-invalid", "true")
        page.set_viewport_size(WIDE)
        expect(second).to_have_value("eight")
        expect(second).to_have_attribute("aria-invalid", "true")
        expect(quote).to_have_text("45.0")
        self.assertEqual(self.posts, [self.url] * 4)

    def test_result_settings_survive_reflow_and_other_submissions(self):
        enhanced = self.start(
            extra=r"""
def render_line(text: str):
    return "001\t" + text
""",
            presentation="""[render_line]
result_label = "Line <output>"
result_hint = "Keep tabs & spaces."
wrap_result = false

[sum]
result_label = "Total"
result_hint = "Before tax."
wrap_result = true
""",
        )
        fallback = self.browser.new_page(java_script_enabled=False)
        fallback.goto(self.url)
        for page in (enhanced, fallback):
            form = page.get_by_role("form", name="Render Line")
            text = "a" * 120 + " <tag>"
            form.get_by_label("Text").fill(text)
            form.get_by_role("button").click()
            output = form.locator("[data-success] pre")
            expect(output).to_have_accessible_name("Line <output>")
            expect(form.get_by_text("Keep tabs & spaces.")).to_be_visible()
            expect(output).to_have_attribute("tabindex", "0")
            expect(output).to_have_css("white-space", "pre")
            self.assertEqual(output.text_content(), "001\t" + text)
            self.narrow(page)
            self.assertTrue(output.evaluate("el => el.scrollWidth > el.clientWidth"))
            add = page.get_by_role("form", name="Sum")
            add.get_by_label("Number1").fill("12")
            add.get_by_label("Number2").fill("8")
            add.get_by_role("button").click()
            total = add.locator("[data-success] pre")
            expect(total).to_have_text("20")
            expect(total).to_have_css("white-space", "pre-wrap")
            expect(add.get_by_role("heading", name="Total")).to_be_visible()
            expect(add.get_by_text("Before tax.")).to_be_visible()
            if page is enhanced:
                expect(output).to_have_accessible_name("Line <output>")
                self.assertEqual(output.text_content(), "001\t" + text)
                self.assertNotEqual(
                    output.get_attribute("id"), total.get_attribute("id")
                )

    def test_authored_stack_order_still_works_without_scripts(self):
        page = self.start(
            settings='[project]\nlayout = "stack"\norder = ["file.py:sum"]\n',
            scripts=False,
        )
        first, second = page.get_by_role("form").all()
        expect(first).to_have_accessible_name("Sum")
        expect(second).to_have_accessible_name("Calculate Shipping")
        self.assertEqual(first.bounding_box()["x"], second.bounding_box()["x"])
        self.assertLess(first.bounding_box()["y"], second.bounding_box()["y"])
        first.get_by_label("Number1").fill("12")
        first.get_by_label("Number2").fill("8")
        first.get_by_role("button").click()
        expect(first.locator("[data-success] pre")).to_have_text("20")
        expect(second.locator("[data-success]")).to_have_count(0)
        self.assertEqual(self.posts, [self.url])

    def grouped(self, layout):
        return self.start(
            extra="""
def estimate_tax(price: int):
    return price / 10

def double(number: int):
    return 2 * number
""",
            settings=f"""[modules."file.py"]
layout = "{layout}"
hidden = ["file.py:sum"]
groups = {{ "file.py:calculate_shipping" = "Quotes", "file.py:estimate_tax" = "Quotes" }}
""",
        )

    def test_grouped_grid_keeps_heading_above_both_tools_at_each_width(self):
        page = self.grouped("grid")
        heading = page.get_by_role("heading", name="Quotes")
        tax = page.get_by_role("form", name="Estimate Tax")
        shipping = page.get_by_role("form", name="Calculate Shipping")
        expect(heading).to_be_visible()
        self.assertEqual(tax.bounding_box()["y"], shipping.bounding_box()["y"])
        for viewport in (WIDE, NARROW):
            page.set_viewport_size(viewport)
            box = heading.bounding_box()
            for form in (tax, shipping):
                tool = form.bounding_box()
                self.assertLess(box["y"] + box["height"], tool["y"])
                self.assertLessEqual(box["x"], tool["x"])
                self.assertGreaterEqual(
                    box["x"] + box["width"], tool["x"] + tool["width"] - 1
                )
        self.narrow(page)
        self.assertLess(shipping.bounding_box()["y"], tax.bounding_box()["y"])
        expect(page.get_by_role("form", name="Sum")).to_have_count(0)

    def test_sidebar_search_matches_groups_and_hides_empty_headings(self):
        page = self.grouped("sidebar")
        self.narrow(page)
        search = page.get_by_role("searchbox", name="Find a function")
        nav = page.get_by_role("navigation", name="Functions")
        quotes = nav.get_by_role("heading", name="Quotes")
        others = nav.get_by_role("heading", name="Other tools")
        expect(page.locator("h2").filter(has_text="Quotes")).to_have_count(1)
        expect(others).to_be_visible()
        search.fill("quotes")
        expect(nav.get_by_role("button")).to_have_count(2)
        expect(quotes).to_be_visible()
        expect(others).to_be_hidden()
        search.fill("price")
        expect(quotes).to_be_visible()
        search.press("Enter")
        price = page.get_by_label("Price")
        expect(price).to_be_focused()
        price.fill("42")
        search.fill("sum")
        expect(nav.get_by_role("heading")).to_have_count(0)
        expect(nav.get_by_text("No matching functions.")).to_be_visible()
        search.fill("other tools")
        expect(others).to_be_visible()
        search.press("Enter")
        expect(page.get_by_role("textbox", name="Number", exact=True)).to_be_focused()
        search.fill("estimate tax")
        search.press("Enter")
        expect(price).to_have_value("42")
        self.assertEqual(self.posts, [])
        fallback = self.browser.new_page(java_script_enabled=False, viewport=NARROW)
        fallback.goto(self.url)
        expect(fallback.get_by_role("heading", name="Quotes")).to_be_visible()
        expect(fallback.get_by_role("heading", name="Other tools")).to_be_visible()
        expect(fallback.get_by_role("form")).to_have_count(3)
        expect(fallback.get_by_role("form", name="Sum")).to_have_count(0)
        self.narrow(fallback)

    def test_sidebar_search_switch_and_return_to_edited_tool(self):
        extra = "".join(
            f"\n\ndef tool_{i}(value: int):\n    return value + {i}\n" for i in range(3)
        )
        page = self.start(extra=extra)
        search = page.get_by_role("searchbox", name="Find a function")
        search.fill("calculate_shipping")
        search.press("Enter")
        weight = page.get_by_label("Weight")
        expect(weight).to_be_focused()
        weight.fill("10")
        weight.press("Enter")
        expect(page.locator("[data-success] pre")).to_have_text("12.5")
        self.narrow(page)
        search.fill("missing")
        expect(page.get_by_text("No matching functions.")).to_be_visible()
        search.fill("sum")
        search.press("Enter")
        first = page.get_by_label("Number1")
        expect(first).to_be_focused()
        first.fill("17")
        page.keyboard.press("Tab")
        second = page.get_by_label("Number2")
        expect(second).to_be_focused()
        search.fill("shipping")
        search.press("Enter")
        expect(weight).to_be_focused()
        expect(weight).to_have_value("10")
        expect(page.get_by_text("12.5")).to_be_visible()
        search.fill("sum")
        search.press("Enter")
        expect(second).to_be_focused()
        expect(first).to_have_value("17")
        self.assertEqual(self.posts, [self.url])
        fallback = self.browser.new_page(java_script_enabled=False)
        fallback.goto(self.url)
        expect(fallback.get_by_role("form")).to_have_count(5)
        fallback.get_by_label("Weight").fill("10")
        fallback.get_by_role("button", name="Calculate Shipping").click()
        expect(fallback.locator("[data-success] pre")).to_have_text("12.5")

    def test_late_sidebar_result_stays_with_its_tool(self):
        page = self.start(
            settings='[project]\nlayout = "sidebar"\n',
            presentation='[calculate_shipping]\ntitle = "Parcel price"\nbutton = "Quote"\n',
        )
        search = page.get_by_role("searchbox", name="Find a function")
        search.fill("cost of shipping")
        nav = page.get_by_role("navigation", name="Functions")
        expect(nav.get_by_role("button", name="Parcel price")).to_be_visible()
        # Pause the submission, switch tools, then release it.
        pending = []
        page.route(self.url, lambda event: pending.append(event), times=1)
        page.get_by_label("Weight").fill("10")
        with page.expect_request(lambda r: r.method == "POST"):
            page.get_by_role("button", name="Quote").click()
        search.fill("number2")
        search.press("Enter")
        first = page.get_by_label("Number1")
        first.fill("17")
        (submission,) = pending
        submission.continue_()
        expect(page.locator("[data-success] pre")).to_have_text("12.5")
        expect(page.locator("[data-success] pre")).to_be_hidden()
        expect(first).to_be_focused()
        expect(first).to_have_value("17")
        self.assertEqual(self.posts, [self.url])
