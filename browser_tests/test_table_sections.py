"""Use one shared table per page, with independent navigation and access."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


GUIDE = Path(__file__).resolve().parents[1] / "research/table-sections-runtime.md"
APP = GUIDE.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]


class TableSections(DevServerTests):
    def setUp(self):
        self.start_dev(APP)

    def visit(self, context, route, heading, cell):
        page = context.new_page()
        page.set_default_timeout(5000)
        page.goto(self.url + route)
        expect(page.get_by_role("heading", name=heading, level=2)).to_be_visible()
        expect(page.get_by_role("cell")).to_have_text(cell)
        self.assertNotIn("internal cost", page.content())
        self.assertNotIn("internal notes", page.content())
        self.assertNotIn("_owner", page.content())
        return page

    def filter_and_page(self, page, key, field, choice, first, second, scripts):
        page.bring_to_front()
        menu = page.get_by_role("combobox", name=field)
        menu.select_option(choice)
        apply = page.get_by_role("button", name="Apply")
        apply.press("Enter")
        expect(page.get_by_role("cell")).to_have_text(first)
        if scripts:
            expect(apply).to_be_focused()
        older = page.get_by_role("link", name="Older")
        with page.expect_response(
            lambda r: r.request.resource_type in ("document", "fetch")
        ) as read:
            older.press("Enter")
        self.assertEqual(
            read.value.request.headers.get("x-hug-table"), key if scripts else None
        )
        expect(page.get_by_role("cell")).to_have_text(second)
        expect(menu).to_have_value(choice)
        self.assertEqual(
            parse_qs(urlsplit(page.url).query),
            {f"filter.{key}.{field.lower()}": [choice], f"cursor.{key}": ["1"]},
        )

    def test_public_tabs_keep_separate_filter_and_cursor(self):
        for scripts in (False, True):
            with (
                self.subTest(scripts=scripts),
                self.browser.new_context(
                    java_script_enabled=scripts, viewport={"width": 320, "height": 720}
                ) as context,
            ):
                library = self.visit(context, "library", "Available now", "Guidebook")
                self.filter_and_page(
                    library, "stock", "Category", "tools", "Drill", "Hammer", scripts
                )
                returns = self.visit(context, "returns", "Available now", "Guidebook")
                expect(returns.get_by_role("combobox")).to_have_value("all")
                returns.get_by_role("link", name="Older").press("Enter")
                expect(returns.get_by_role("cell")).to_have_text("Drill")
                self.assertEqual(
                    parse_qs(urlsplit(returns.url).query), {"cursor.stock": ["1"]}
                )
                library.reload()
                expect(library.get_by_role("cell")).to_have_text("Hammer")
                expect(library.get_by_role("combobox")).to_have_value("tools")
                self.assertLessEqual(
                    library.evaluate("document.documentElement.scrollWidth"), 320
                )

    def test_two_accounts_different_headings_and_revoked_refresh(self):
        revoked = self.root / "revoked"
        for scripts in (False, True):
            revoked.unlink(missing_ok=True)
            with (
                self.subTest(scripts=scripts),
                self.browser.new_context(
                    java_script_enabled=scripts,
                    extra_http_headers={"Authorization": "Demo Ada"},
                ) as ada,
                self.browser.new_context(
                    java_script_enabled=scripts,
                    extra_http_headers={"Authorization": "Demo Lin"},
                ) as lin,
            ):
                queue = self.visit(ada, "queue", "Your tasks", "Drill open")
                self.filter_and_page(
                    queue, "work", "Status", "done", "Drill done", "Pump done", scripts
                )
                desk = self.visit(lin, "desk", "Repairs", "Hammer open")
                expect(desk.get_by_role("combobox")).to_have_value("open")
                self.assertNotIn("Pump done", desk.content())
                revoked.touch()
                for page, prior in ((queue, "Pump done"), (desk, "Hammer open")):
                    page.bring_to_front()
                    with page.expect_response(lambda r: r.status == 403) as denied:
                        page.get_by_role("link", name="Refresh").press("Enter")
                    self.assertEqual(
                        denied.value.request.is_navigation_request(), not scripts
                    )
                    expect(page.get_by_role("table")).to_have_count(0)
                    self.assertNotIn(prior, page.content())
                    if scripts:
                        expect(
                            page.get_by_text("This table is no longer available.")
                        ).to_be_focused()
