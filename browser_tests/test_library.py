"""Edit the real sample in two separate browser sessions on one catalog."""

from pathlib import Path

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


class LibraryBrowser(DevServerTests):
    def test_two_editors(self):
        example = Path(__file__).resolve().parents[1] / "examples/library/books.py"
        self.start_dev(example.read_text(encoding="utf-8"))

        def enter(actor, scripts):
            page = self.browser.new_page(
                extra_http_headers={"Authorization": f"Demo {actor}"},
                java_script_enabled=scripts,
            )
            page.goto(self.url)
            expect(
                page.get_by_role("heading", name=f"Library for {actor}")
            ).to_be_visible()
            return page

        def rename(page, book, original, title, actor):
            page.get_by_role("link", name=book).click()
            cells = page.get_by_role("table").get_by_role("cell")
            expect(cells).to_have_text([original, "Catalog"])
            page.get_by_role("textbox", name="Title").fill(title)
            page.get_by_role("button", name="Save title").click()
            expect(cells).to_have_text([title, actor, original, "Catalog"])
            page.get_by_role("link", name="Library").click()

        ada = enter("Ada", True)
        lin = enter("Lin", False)
        expect(lin.get_by_role("link", name="Book 8")).to_have_count(0)
        rename(ada, "Book 8", "Modern Gardens", "Greenhouses", "Ada")
        rename(lin, "Book 7", "Local History", "Atlas", "Lin")

        # Both sessions share the catalog. Each revision belongs to one book.
        ada.get_by_role("link", name="Book 7").click()
        expect(ada.get_by_role("table").get_by_role("cell")).to_have_text(
            ["Atlas", "Lin", "Local History", "Catalog"]
        )
        denied = lin.goto(self.url.rstrip("/") + "/books/8")
        self.assertEqual(denied.status, 403)
        expect(lin.get_by_role("table")).to_have_count(0)
        expect(lin.locator("body")).not_to_contain_text("Greenhouses")
