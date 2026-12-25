"""Build two protected pages in hug studio, then run them with Hug alone."""

import os
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_runtime import EXAMPLES, HUG, SUFFIX, request, server

LEDGER = (EXAMPLES / "expenses/expenses.py").read_bytes()
ACTIONS = (HERE / "expenses.py").read_bytes()
ENTRY = b"""import hug
from expenses import account, categorize, mine, record, report
from expenses import authorize, eligible, reviewer


@hug.page("/", provide={"_actor": account})
def personal(*, _actor):
    categorize_form = hug.form(
        categorize,
        button="Set category",
        clear_on_success=["expense_id"],
        focus_on_success="expense_id",
    )
    record_form = hug.form(
        record,
        button="Record expense",
        clear_on_success=["purpose", "amount_cents"],
        focus_on_success="purpose",
    )
    report_form = hug.form(report, button="Show report")
    return hug.column(
        hug.heading("My expenses"),
        record_form,
        hug.table(
            mine,
            columns=["id", "purpose", "amount_cents", "status"],
            page_size=20,
            refresh_on=record_form.success,
        ),
        hug.text("Use filing revision 0 for new entries. To refile, choose Show report and enter the latest revision."),
        categorize_form,
        report_form,
    )


@hug.page("/review", provide={"_actor": reviewer})
def review(*, _actor):
    authorize_form = hug.form(
        authorize,
        button="Approve expense",
        clear_on_success=["expense_id"],
        focus_on_success="expense_id",
    )
    return hug.column(
        hug.heading("Ready for approval"),
        authorize_form,
        hug.table(
            eligible,
            columns=["id", "purpose", "amount_cents", "submitted_by"],
            page_size=20,
            refresh_on=authorize_form.success,
        ),
    )
"""


class Expenses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.worker).with_name("hug" + SUFFIX)
        if cls.hug.read_bytes() != HUG.read_bytes():
            raise RuntimeError("Install matching Hug wheels.")
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Studio expenses "))
        )
        self.ledger = self.root / "ledger.py"
        self.actions = self.root / "expenses.py"
        self.entry = self.root / "app.py"
        self.db = self.root / "expenses.sqlite3"
        self.ledger.write_bytes(LEDGER)
        self.actions.write_bytes(ACTIONS)

    def create(self):
        marker = b'\nfrom pathlib import Path\nPath("imported").touch()\n'
        self.actions.write_bytes(ACTIONS + marker)
        with (
            server(
                self.root, HUG, "design", ".", "--no-open", python=sys.executable
            ) as editor,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(5000)
            page.goto(editor.geturl())
            dialog = page.get_by_role("dialog")

            def button(name):
                return page.get_by_role("button", name=name, exact=True)

            def draft(name, route, heading, provider):
                dialog.get_by_label("Page function").fill(name)
                dialog.get_by_label("Route", exact=True).fill(route)
                dialog.get_by_label("Page heading").fill(heading)
                access = dialog.get_by_label("Page access")
                option = access.locator("option").filter(
                    has_text=provider + " · expenses.py:"
                )
                access.select_option(label=option.inner_text())
                button("Create draft").press("Enter")

            def form(name, caption, *clear):
                page.get_by_label("Search components").fill(name)
                button(f"Add form · {name} in expenses.py").press("Enter")
                page.get_by_label("Button caption").fill(caption)
                for key in clear:
                    page.get_by_role("checkbox", name=key, exact=True).check()
                if clear:
                    page.get_by_label("Focus on success").select_option(clear[0])

            def table(name, columns, after):
                page.get_by_label("Search components").fill(name)
                button(f"Add table · {name} in expenses.py").press("Enter")
                dialog.get_by_label("Public columns").fill(columns)
                dialog.get_by_role("button", name="Add table", exact=True).press(
                    "Enter"
                )
                page.get_by_label("Refresh after").select_option(after + "_form")

            def save(name, provider, after):
                preview = page.frame_locator("#preview")
                expect(preview.locator("form,script")).to_have_count(0)
                expect(preview.locator("body")).not_to_contain_text("_actor")
                page.keyboard.press("Control+s")
                diff = dialog.locator("pre")
                expect(diff).to_contain_text('provide={"_actor": ' + provider + "}")
                expect(diff).to_contain_text(f"refresh_on={after}_form.success")
                expect(button("Save changes")).to_be_disabled()
                dialog.get_by_role("checkbox").press("Space")
                button("Save changes").press("Enter")
                expect(page.locator("#function")).to_have_text(name)
                expect(page.locator("#properties")).to_contain_text("expenses.py:")
                self.assertFalse(self.db.exists())

            dialog.get_by_role("button", name="New page").press("Enter")
            draft("personal", "/", "My expenses", "account")
            form("record", "Record expense", "purpose", "amount_cents")
            table("mine", "id, purpose, amount_cents, status", "record")
            page.get_by_label("Search components").fill("")
            button("Add text").press("Enter")
            page.get_by_label("Text", exact=True).fill(
                "Use filing revision 0 for new entries. To refile, choose Show report and enter the latest revision."
            )
            form("categorize", "Set category", "expense_id")
            form("report", "Show report")
            save("personal", "account", "record")
            button("Manage page").press("Enter")
            button("Add page to this file").press("Enter")
            draft("review", "/review", "Ready for approval", "reviewer")
            form("authorize", "Approve expense", "expense_id")
            table("eligible", "id, purpose, amount_cents, submitted_by", "authorize")
            save("review", "reviewer", "authorize")

        self.assertEqual(self.ledger.read_bytes(), LEDGER)
        self.assertEqual(self.actions.read_bytes(), ACTIONS + marker)
        self.assertEqual(self.entry.read_bytes(), ENTRY)
        self.assertFalse((self.root / "imported").exists())
        self.actions.write_bytes(ACTIONS)

    @contextmanager
    def app(self, actor):
        self.assertEqual(self.ledger.read_bytes(), LEDGER)
        self.assertEqual(self.actions.read_bytes(), ACTIONS)
        self.assertEqual(self.entry.read_bytes(), ENTRY)
        with (
            patch.dict(os.environ, EXPENSES_ACTOR=actor),
            server(self.root, self.hug, "dev", "app.py", python=self.worker) as local,
        ):
            yield local

    def project_page(self, local, path):
        page = self.enterContext(self.browser.new_page())
        page.set_default_timeout(5000)
        self.assertEqual(page.goto("http://" + local.netloc + path).status, 200)
        self.assertNotIn('name="_actor"', page.content())
        return page

    def post(self, local, path, form, status, **fields):
        markup, cookie = request(local, path)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', markup)[1]
        body = urlencode({"_hug_csrf": token, "_hug_form": form, **fields})
        headers = {
            "Cookie": cookie.split(";")[0],
            "Content-Type": "application/x-www-form-urlencoded",
        }
        return request(local, path, body, headers, status)[0]

    def click(self, page, caption, status=303):
        with page.expect_response(lambda r: r.request.method == "POST") as response:
            page.get_by_role("button", name=caption, exact=True).press("Enter")
        self.assertEqual(response.value.status, status)

    def test_create_file_filter_and_reopen_after_approval(self):
        self.create()
        with self.app("alex") as owner:
            request(owner, "/review", status=403)
            page = self.project_page(owner, "/")
            purpose = page.locator('[name="purpose"]')
            amount = page.locator('[name="amount_cents"]')
            purpose.fill("Train")
            amount.fill("-1")
            self.click(page, "Record expense", 400)
            expect(amount).to_have_attribute("data-code", "input_error")
            expect(amount).to_have_value("-1")
            expect(purpose).to_have_value("Train")
            expect(page.locator("tbody tr")).to_have_count(0)

            for text, price in (("Train", 50000), ("Lunch", 850), ("Hotel", 50001)):
                purpose.fill(text)
                amount.fill(str(price))
                self.click(page, "Record expense")
                expect(page.locator("tbody")).to_contain_text(text)
                expect(amount).to_have_value("")
                expect(purpose).to_be_focused()
                expect(amount).not_to_have_attribute("aria-invalid", "true")
            filing = page.locator('[data-hug-form="categorize"]')
            expect(
                page.get_by_text(
                    "Use filing revision 0 for new entries. To refile, choose Show report and enter the latest revision.",
                    exact=True,
                )
            ).to_be_visible()
            expect(filing.locator('[name="filing_revision"]')).to_have_value("0")
            for number, revision, value in (
                (1, 0, "Supplies"),
                (1, 1, "Travel"),
                (2, 0, "Meals"),
            ):
                filing.locator('[name="expense_id"]').fill(str(number))
                filing.locator('[name="filing_revision"]').fill(str(revision))
                filing.locator('[name="category"]').select_option(value)
                self.click(page, "Set category")
                expect(filing).to_contain_text(
                    f"Filed expense {number} under {value}. Filing revision {revision + 1}."
                )
            self.report(
                page,
                "All",
                "All",
                [
                    "Status All · Category All · 100,851 cents",
                    "Meals  850 cents",
                    "Travel  50,000 cents",
                    "Unfiled  50,001 cents",
                    "Showing 3 of 3",
                    "#3 Pending · Unfiled · Filing revision 0 · 50,001 cents · Hotel",
                    "#2 Pending · Meals · Filing revision 1 · 850 cents · Lunch",
                    "#1 Pending · Travel · Filing revision 2 · 50,000 cents · Train",
                ],
            )
            self.report(
                page,
                "Pending",
                "Travel",
                [
                    "Status Pending · Category Travel · 50,000 cents",
                    "Travel  50,000 cents",
                    "Showing 1 of 1",
                    "#1 Pending · Travel · Filing revision 2 · 50,000 cents · Train",
                ],
            )

        with self.app("max") as manager, self.app("lee") as finance:
            queue = self.project_page(manager, "/review")
            other = self.project_page(finance, "/review")
            expect(queue.locator("tbody")).not_to_contain_text("Hotel")
            expect(other.locator("tbody")).to_contain_text("Hotel")
            for view in (queue, other):
                expect(view.locator("tbody")).to_contain_text("Train")
                self.assertNotIn("Travel", view.content())
                view.locator('[name="expense_id"]').fill("1")
            self.click(queue, "Approve expense")
            expect(queue.locator("tbody")).not_to_contain_text("Train")
            self.click(other, "Approve expense", 403)
            self.post(manager, "/review", "authorize", 403, expense_id=3)
            self.post(finance, "/review", "authorize", 303, expense_id=3)

        with self.app("alex") as reopened:
            page = self.project_page(reopened, "/")
            self.report(
                page,
                "Approved",
                "All",
                [
                    "Status Approved · Category All · 100,001 cents",
                    "Travel  50,000 cents",
                    "Unfiled  50,001 cents",
                    "Showing 2 of 2",
                    "#3 Approved · Unfiled · Filing revision 0 · 50,001 cents · Hotel",
                    "#1 Approved · Travel · Filing revision 2 · 50,000 cents · Train",
                ],
            )
            self.report(
                page,
                "Approved",
                "Meals",
                ["Status Approved · Category Meals · 0 cents", "Showing 0 of 0"],
            )
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute("SELECT approved_by FROM expenses ORDER BY id").fetchall(),
                [("max",), (None,), ("lee",)],
            )

    def report(self, page, status, category, expected):
        form = page.locator('[data-hug-form="report"]')
        form.locator('[name="status"]').select_option(status)
        form.locator('[name="category"]').select_option(category)
        self.click(page, "Show report")
        expect(form.locator("pre")).to_have_text("\n".join(expected))
        self.assertEqual(form.locator("pre").text_content().splitlines(), expected)

    def test_reject_self_cross_team_and_forged_identity(self):
        self.entry.write_bytes(ENTRY)
        with self.app("") as guest:
            for route in ("/", "/review"):
                request(guest, route, status=403)
        self.assertFalse(self.db.exists())
        with self.app("max") as manager:
            self.post(
                manager,
                "/",
                "record",
                400,
                purpose="Forged",
                amount_cents=900,
                _actor="lee",
            )
            self.post(
                manager, "/", "record", 303, purpose="Personal taxi", amount_cents=800
            )
            self.post(manager, "/review", "authorize", 403, expense_id=1)
            self.post(manager, "/", "categorize", 400, expense_id=1, category="Other")
            self.post(manager, "/", "categorize", 303, expense_id=1, category="Travel")
        with self.app("pat") as warehouse:
            for route in ("/", "/review"):
                self.assertNotIn("Personal taxi", request(warehouse, route)[0])
            self.post(warehouse, "/review", "authorize", 403, expense_id=1)
        with self.app("lee") as finance:
            personal = self.project_page(finance, "/")
            self.assertNotIn("Personal taxi", personal.content())
            self.report(
                personal,
                "All",
                "All",
                ["Status All · Category All · 0 cents", "Showing 0 of 0"],
            )
            self.post(finance, "/", "categorize", 403, expense_id=1, category="Meals")
            self.post(finance, "/review", "authorize", 400, expense_id=1, _actor="max")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT purpose,submitted_by,approved_by FROM expenses"
                ).fetchall(),
                [("Personal taxi", "max", None)],
            )
            self.assertEqual(
                db.execute("SELECT * FROM filing").fetchall(), [(1, "Travel", 1)]
            )

    def test_filter_before_limiting_and_total_all_matching_rows(self):
        self.entry.write_bytes(ENTRY)
        with self.app("alex") as owner:
            for number in range(1, 22):
                self.post(
                    owner,
                    "/",
                    "record",
                    303,
                    purpose=f"Supply {number}",
                    amount_cents=number,
                )
            self.post(owner, "/", "categorize", 303, expense_id=1, category="Supplies")
            page = self.project_page(owner, "/")
            expect(page.locator("tbody tr")).to_have_count(20)
            self.report(
                page,
                "All",
                "All",
                [
                    "Status All · Category All · 231 cents",
                    "Supplies  1 cent",
                    "Unfiled  230 cents",
                    "Showing 20 of 21",
                    *(
                        f"#{n} Pending · Unfiled · Filing revision 0 · {n} cents · Supply {n}"
                        for n in range(21, 1, -1)
                    ),
                ],
            )
            self.report(
                page,
                "All",
                "Supplies",
                [
                    "Status All · Category Supplies · 1 cent",
                    "Supplies  1 cent",
                    "Showing 1 of 1",
                    "#1 Pending · Supplies · Filing revision 1 · 1 cent · Supply 1",
                ],
            )


if __name__ == "__main__":
    unittest.main()
