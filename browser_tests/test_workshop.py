"""Exercise real form submissions at phone widths using the installed worker."""

import json
import secrets
import time
from pathlib import Path

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/workshop"


class WorkshopTests(DevServerTests):
    def test_phone_history_and_correction(self):
        self.start_dev((EXAMPLES / "journal/file.py").read_text(encoding="utf-8"))
        page = self.browser.new_page(
            viewport={"width": 360, "height": 800}, has_touch=True
        )
        page.goto(self.url)
        expect(page.get_by_text("No entries yet.")).to_be_visible()
        page.locator('[name="task"]').select_option(label="Sand")
        quantity = page.locator('[name="quantity"]')
        quantity.fill("3")
        note = page.locator('[name="note"]')
        note.fill("Birch")
        minutes = page.locator('[name="minutes_ago"]')
        minutes.fill("30")
        page.get_by_role("button", name="Record activity").tap()
        row = page.locator("tbody tr")
        expect(row).to_have_count(1)
        expect(row.locator("td").last).to_have_text("Birch")
        expect(note).to_have_value("")
        expect(minutes).to_have_value("0")
        expect(page.locator('[name="task"]')).to_be_focused()
        before = row.locator("td").all_text_contents()
        self.assertEqual(before[:2], ["1", "1"])
        self.assertTrue(before[2])
        self.assertEqual(before[3:], ["Sand", "3", "Birch"])
        for width in (320, 390, 430):
            page.set_viewport_size({"width": width, "height": 840})
            self.assertTrue(
                page.locator(".scroll").evaluate("e => e.scrollWidth <= e.clientWidth")
            )
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
        note.fill("Draft")
        for field, value in (("entry", "1"), ("revision", "1"), ("new_quantity", "4")):
            page.locator(f'[name="{field}"]').fill(value)
        edit = page.get_by_role("button", name="Correct quantity")
        edit.press("Enter")
        expect(row.locator("td").nth(1)).to_have_text("2")
        before[1], before[4] = "2", "4"
        self.assertEqual(row.locator("td").all_text_contents(), before)
        expect(note).to_have_value("Draft")
        page.locator('[name="new_quantity"]').fill("5")
        edit.tap()
        expect(page.get_by_text("Refresh Recent", exact=False).first).to_be_visible()
        self.assertEqual(row.locator("td").all_text_contents(), before)
        page.get_by_role("button", name="Record activity").tap()
        expect(row).to_have_count(2)
        page.reload()
        self.assertEqual(row.last.locator("td").all_text_contents(), before)

    def test_two_members_and_revocation(self):
        self.start_dev((EXAMPLES / "shared/file.py").read_text(encoding="utf-8"))
        sessions = self.root / "sessions.json"
        members = {
            name: {"token": secrets.token_hex(32), "expires": time.time() + 60}
            for name in ("Ada", "Lin")
        }
        sessions.write_text(json.dumps(members))
        self.assertEqual(self.browser.new_page().goto(self.url).status, 403)

        def client(name):
            page = self.browser.new_page(viewport={"width": 390, "height": 844})
            token = members[name]["token"]
            page.set_extra_http_headers({"Authorization": "Bearer " + token})
            self.assertEqual(page.goto(self.url).status, 200)
            self.assertNotIn(token, page.content())
            return page

        a, b = client("Ada"), client("Lin")
        a.locator('[name="note"]').fill("Oak")
        a.get_by_role("button", name="Record").click()
        expect(a.locator("tbody")).to_contain_text("Oak")
        b.get_by_role("link", name="Refresh", exact=True).click()
        expect(b.locator("tbody")).to_contain_text("Oak")
        for page, replacement in ((a, "Ash"), (b, "Pine")):
            for name, value in (
                ("entry", "1"),
                ("revision", "1"),
                ("replacement", replacement),
            ):
                page.locator(f'[name="{name}"]').fill(value)
        b.get_by_role("button", name="Correct").click()
        expect(b.locator("tbody")).to_contain_text("Pine")
        a.get_by_role("button", name="Correct").click()
        expect(a.get_by_text("Refresh and review", exact=False).first).to_be_visible()
        a.get_by_role("link", name="Refresh", exact=True).click()
        expect(a.locator("tbody td")).to_have_text(["1", "2", "Pine", "Ada", "Lin"])
        expect(a.locator('[name="replacement"]')).to_have_value("Ash")
        a.locator('[name="revision"]').fill("2")
        a.get_by_role("button", name="Correct").click()
        expect(a.locator("tbody td")).to_have_text(["1", "3", "Ash", "Ada", "Ada"])
        del members["Lin"]
        sessions.write_text(json.dumps(members))
        b.locator('[name="note"]').fill("Denied")
        with b.expect_response(lambda r: r.request.method == "POST") as denied:
            b.get_by_role("button", name="Record").click()
        self.assertEqual(denied.value.status, 403)
        expect(b.locator("tbody")).to_have_count(0)
        a.reload()
        expect(a.locator("tbody td")).to_have_text(["1", "3", "Ash", "Ada", "Ada"])
        members["Ada"]["expires"] = 0
        sessions.write_text(json.dumps(members))
        self.assertEqual(a.reload().status, 403)

    def test_one_button_and_lost_receipt(self):
        self.start_dev((EXAMPLES / "quick/file.py").read_text(encoding="utf-8"))
        page = self.browser.new_page(
            viewport={"width": 360, "height": 800}, has_touch=True
        )
        page.goto(self.url)
        button = page.get_by_role("button", name="Record one finished piece")
        expect(button).to_be_visible()
        writes = []

        def lose_receipt(route):
            if route.request.method != "POST":
                route.continue_()
                return
            # Deliver the write, then lose the redirect before it reaches the client.
            response = route.fetch(max_redirects=0)
            writes.append(response.status)
            route.abort()

        page.route(self.url, lose_receipt)
        button.tap()
        expect(
            page.get_by_text("Could not confirm submission.", exact=False)
        ).to_be_visible()
        self.assertEqual(writes, [303])
        page.get_by_role("link", name="Refresh", exact=True).click()
        expect(page.locator("tbody tr")).to_have_count(1)
        page.reload()
        expect(page.locator("tbody tr")).to_have_count(1)
        self.assertEqual(writes, [303])
        page.unroute(self.url)
        button.press("Enter")
        expect(page.locator("tbody tr")).to_have_count(2)

    def test_offline_before_send(self):
        self.start_dev((EXAMPLES / "quick/file.py").read_text(encoding="utf-8"))
        page = self.browser.new_page()
        page.goto(self.url)
        page.context.set_offline(True)
        page.get_by_role("button", name="Record one finished piece").click()
        expect(
            page.get_by_text("Could not confirm submission.", exact=False)
        ).to_be_visible()
        page.context.set_offline(False)
        page.get_by_role("link", name="Refresh", exact=True).click()
        expect(page.locator(".announce")).to_have_text("Table refreshed.")
        self.assertFalse((self.root / "pieces.sqlite3").exists())
