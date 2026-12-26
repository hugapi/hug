"""Use a reviewed, bound library function only inside a protected application."""

from pathlib import Path

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests

APP = Path(__file__).resolve().parents[1] / "research" / "guarded-library.py"


class GuardedLibrary(DevServerTests):
    def test_repeated_submission_and_stale_account(self):
        self.start_dev(APP.read_text(encoding="utf-8"))
        for scripts in (False, True):
            with (
                self.subTest(scripts=scripts),
                self.browser.new_context(java_script_enabled=scripts) as context,
            ):
                account = self.root / "account"
                account.write_text("Ada")
                opened = self.root / "opened"
                opened.unlink(missing_ok=True)
                page = context.new_page()
                year = page.get_by_role("textbox", name="Year")
                submit = page.get_by_role("button", name="Check leap year")
                self.assertEqual(page.goto(self.url).status, 403)
                expect(year).to_have_count(0)
                self.assertFalse(opened.exists())
                context.set_extra_http_headers(
                    {"Authorization": "Demo synthetic-value"}
                )
                self.assertEqual(page.goto(self.url).status, 200)
                expect(year).to_be_visible()
                self.assertTrue(opened.exists())
                self.assertNotIn("synthetic-value", page.content())
                page.keyboard.press("Tab")
                for value, result in (
                    ("1900", "false"),
                    ("2000", "true"),
                    ("2004", None),
                ):
                    expect(year).to_be_focused()
                    expect(year).to_be_empty()
                    page.keyboard.type(value)
                    expect(year).to_have_value(value)
                    page.keyboard.press("Tab")
                    expect(submit).to_be_focused()
                    if result is None:
                        # Same credential. The provider now resolves to another account.
                        account.write_text("Lin")
                    with page.expect_response(
                        lambda r: r.request.method == "POST"
                    ) as sent:
                        page.keyboard.press("Enter")
                    self.assertEqual(sent.value.status, 303 if result else 409)
                    receipt = page.locator("[data-success] pre")
                    if result:
                        expect(receipt).to_have_text(result)
                    else:
                        expect(receipt).to_have_count(0)
                        if scripts:
                            expect(
                                page.get_by_text("Form unavailable.", exact=False)
                            ).to_be_focused()
                            self.assertEqual(page.goto(self.url).status, 200)
                        else:
                            expect(
                                page.get_by_role("heading", name="Form out of date")
                            ).to_be_visible()
                            expect(year).to_have_count(0)
                            link = page.get_by_role("link", name="Open this page again")
                            page.keyboard.press("Tab")
                            expect(link).to_be_focused()
                            with page.expect_request(self.url) as fresh:
                                page.keyboard.press("Enter")
                            self.assertEqual(fresh.value.method, "GET")
                expect(year).to_be_empty()
                expect(page.locator("[data-success]")).to_have_count(0)
        self.assertNotIn("synthetic-value", self.log.read_text())
