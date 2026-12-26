"""Synthetic accounts sharing one disposable studio ledger. No external sign-in."""

import os
import re
import secrets
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_expenses import ACTIONS, ENTRY, LEDGER
from test_runtime import HUG, RUNTIME, SUFFIX, request, server

TRIAL = b"""import os
import secrets
from pathlib import Path
from threading import Barrier

Path("imported").touch()
_pair = Barrier(2, timeout=3)

def _together():
    # During paired submissions both writers must arrive before either can proceed.
    if Path("pair").exists():
        _pair.wait()

def account(request) -> str:
    scheme, _, supplied = (request.authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied.isascii():
        raise PermissionError
    matches = [
        name for name in ledger.ACCOUNTS
        if (token := os.environ.get("STUDIO_TEST_" + name.upper()))
        and secrets.compare_digest(token, supplied)
    ]
    if len(matches) != 1:
        raise PermissionError
    return matches[0]


"""


def signed_project():
    # Keep the example's transactions and policy. Pass an explicit Actor to both
    # writes in this test copy instead of selecting one employee for the process.
    ledger = LEDGER
    for signature in (
        b"submit(purpose: str, amount_cents: int)",
        b"approve(expense_id: int)",
    ):
        before, after = ledger.split(b"@hug.cli()\ndef " + signature)
        ledger = (
            before
            + b"def "
            + signature[:-1]
            + b", *, actor: Actor)"
            + after.replace(b"    actor = _actor()\n", b"", 1)
        )
    start, rest = ACTIONS.split(b"def account(request)")
    _, tail = rest.split(b"def reviewer")
    actions = start + TRIAL + b"def reviewer" + tail
    for old, new in (
        (
            b"actor = ledger._actor()\n    if actor.id != name:",
            b"actor = ledger.ACCOUNTS.get(name)\n    if actor is None:",
        ),
        (
            b"    _owner(_actor)\n    if not purpose",
            b"    owner = _owner(_actor)\n    if not purpose",
        ),
        (
            b"number = ledger.submit(purpose, amount_cents)",
            b"_together()\n        number = ledger.submit(purpose, amount_cents, actor=owner)",
        ),
        (
            b"_filing_table(db, writing=True)",
            b"_together()\n        _filing_table(db, writing=True)",
        ),
        (
            b"_reviewer(_actor)\n    return ledger.approve(expense_id)",
            b"actor = _reviewer(_actor)\n    _together()\n    return ledger.approve(expense_id, actor=actor)",
        ),
    ):
        before, after = actions.split(old)
        actions = before + new + after
    return {"app.py": ENTRY, "expenses.py": actions, "ledger.py": ledger}


# This project gets its own empty ledger. The receipt lives on the expense
# itself, so a failed write cannot leave a separate reservation behind.
RECEIPT_SUBMIT = b'''class ReferenceConflict(Exception):
    pass


class ChargeLimit(Exception):
    pass


def submit(
    purpose: str, amount_cents: int, receipt_reference: str, *, actor: Actor
) -> tuple[int, bool]:
    """Return the expense number and whether this submission created it."""
    if not purpose or not receipt_reference or type(amount_cents) is not int or amount_cents < 0:
        raise ValueError("Invalid expense.")
    with _ledger() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            """SELECT id, purpose, amount_cents FROM expenses
               WHERE team = ? AND submitted_by = ? AND receipt_reference = ?""",
            (actor.team, actor.id, receipt_reference),
        ).fetchone()
        if previous is not None:
            if (previous["purpose"], previous["amount_cents"]) != (purpose, amount_cents):
                raise ReferenceConflict
            return previous["id"], False

        if sum(_totals(db, actor).values()) + amount_cents > ACCOUNT_LIMIT_CENTS:
            raise ChargeLimit
        row = db.execute(
            """INSERT INTO expenses (team, submitted_by, receipt_reference, purpose, amount_cents)
               VALUES (?, ?, ?, ?, ?)""",
            (actor.team, actor.id, receipt_reference, purpose, amount_cents),
        )
        if row.rowcount != 1 or row.lastrowid is None:
            raise RuntimeError("Expense was not recorded.")
        return row.lastrowid, True


'''


RECEIPT_RECORD = b'''def record(
    receipt_reference: str,
    purpose: Annotated[str, hug.NonEmpty()],
    amount_cents: int,
    *,
    _actor: str,
) -> str:
    """Use the same receipt reference and details to confirm a previous submission."""
    import re

    owner = _owner(_actor)
    reference = receipt_reference.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,47}", reference):
        raise hug.InputError(
            "receipt_reference", "Use up to 48 letters, digits or hyphens. Start with a letter or digit."
        )
    if not purpose.strip():
        raise hug.InputError("purpose", "Describe the expense.")
    if not 0 <= amount_cents <= ledger.ACCOUNT_LIMIT_CENTS:
        raise hug.InputError("amount_cents", "Enter whole USD cents within the account limit.")
    _together()
    try:
        number, created = ledger.submit(purpose.strip(), amount_cents, reference.upper(), actor=owner)
    except ledger.ReferenceConflict as error:
        raise hug.InputError(
            "receipt_reference", "This receipt has different details. Check the original before trying again."
        ) from error
    except ledger.ChargeLimit as error:
        raise hug.InputError("amount_cents", "This expense would exceed your account limit.") from error
    if not created:
        return f"Already recorded as expense {number}. No new expense was added."
    return f"Recorded expense {number}. Choose a category below."


'''


def receipt_project():
    project = signed_project()
    schema, commands = project["ledger.py"].split(b"def submit(")
    _, remaining = commands.split(b"@hug.cli()\ndef recent(")
    schema = schema.replace(
        b"approved_by TEXT CHECK (approved_by <> submitted_by)",
        b"""approved_by TEXT CHECK (approved_by <> submitted_by),
                receipt_reference TEXT NOT NULL,
                UNIQUE (team, submitted_by, receipt_reference)""",
    )
    project["ledger.py"] = (
        schema + RECEIPT_SUBMIT + b"@hug.cli()\ndef recent(" + remaining
    )
    actions, read = project["expenses.py"].split(b"def record(")
    _, rest = read.split(b"def mine(")
    project["expenses.py"] = (
        actions
        + RECEIPT_RECORD
        + b"def mine("
        + rest.replace(
            b"SELECT id, purpose, amount_cents,",
            b"SELECT id, receipt_reference, purpose, amount_cents,",
            1,
        )
    )
    project["app.py"] = (
        ENTRY.replace(
            b"        record_form,",
            b"""        hug.text("Use one reference per receipt. If confirmation is lost, check your list. To retry, use the same reference, purpose and amount."),
        record_form,""",
        )
        .replace(
            b'clear_on_success=["purpose", "amount_cents"]',
            b'clear_on_success=["receipt_reference", "purpose", "amount_cents"]',
        )
        .replace(
            b'columns=["id", "purpose", "amount_cents", "status"]',
            b'columns=["id", "receipt_reference", "purpose", "amount_cents", "status"]',
        )
        .replace(b'focus_on_success="purpose"', b'focus_on_success="receipt_reference"')
    )
    return project


class Sessions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        if cls.worker == HUG or cls.worker.read_bytes() != HUG.read_bytes():
            raise RuntimeError(
                "Set GUIBUILDER_HUG_ONLY_PYTHON to a matching separate Hug environment."
            )
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.root = Path(
            self.enterContext(
                tempfile.TemporaryDirectory(prefix="Concurrent expenses ")
            )
        )
        self.db = self.root / "expenses.sqlite3"
        self.install(signed_project())

    def install(self, project):
        self.project = project
        for path, source in self.project.items():
            (self.root / path).write_bytes(source)

    def edit(self):
        with (
            server(
                self.root,
                HUG,
                "design",
                "app.py:personal",
                "--no-open",
                python=sys.executable,
            ) as url,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(5000)
            page.goto(url.geturl())
            preview = page.frame_locator("#preview")
            preview.get_by_role("heading", name="My expenses").click()
            page.get_by_role("button", name="Edit display text").press("Enter")
            page.locator("#prop-text").fill("My studio expenses")
            expect(preview.locator("h1")).to_have_text("My studio expenses")
            page.keyboard.press("Control+s")
            expect(page.get_by_role("dialog").locator("pre")).to_contain_text(
                "My studio expenses"
            )
            page.get_by_role("button", name="Save changes").press("Enter")
            expect(page.locator("#status")).to_have_text("Saved")
        self.project["app.py"] = self.project["app.py"].replace(
            b"My expenses", b"My studio expenses"
        )
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.project
        )

    @contextmanager
    def run_app(self):
        for name, expected in self.project.items():
            self.assertEqual((self.root / name).read_bytes(), expected)
        self.tokens = {
            name: secrets.token_hex(32) for name in ("alex", "jo", "max", "lee", "pat")
        }
        values = {"STUDIO_TEST_" + k.upper(): v for k, v in self.tokens.items()}
        with ExitStack() as stack:
            with patch.dict(os.environ, values, EXPENSES_ACTOR=""):
                self.host = stack.enter_context(
                    server(self.root, self.worker, "dev", "app.py", python=RUNTIME)
                )
            yield

    def headers(self, name):
        return {"Authorization": "Bearer " + self.tokens[name]}

    def sql(self, query):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(query).fetchall()

    def send(self, user, form, **values):
        path = "/review" if form == "authorize" else "/"
        headers = self.headers(user)
        page, cookie = request(self.host, path, headers=headers)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        body = urlencode(dict(_hug_csrf=token, _hug_form=form, **values))
        headers.update(
            {
                "Cookie": cookie.split(";")[0],
                "Content-Type": "application/x-www-form-urlencoded",
            }
        )
        with closing(
            HTTPConnection(self.host.hostname, self.host.port, timeout=8)
        ) as client:
            client.request("POST", path, body, headers)
            response = client.getresponse()
            response.read()
            return response.status

    def paired(self, form, first, second, expected=(303, 303)):
        gate = self.root / "pair"
        gate.touch()
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                attempts = [
                    pool.submit(self.send, user, form, **values)
                    for user, values in (first, second)
                ]
                statuses = [r.result() for r in attempts]
        finally:
            gate.unlink()
        self.assertCountEqual(statuses, expected)
        return statuses

    def test_concurrent_filing_and_approval(self):
        with self.run_app():
            request(self.host, "/", status=403)
            request(self.host, "/review", headers=self.headers("alex"), status=403)
            self.paired(
                "record",
                ("alex", {"purpose": "Rail", "amount_cents": 3100}),
                ("jo", {"purpose": "Paper", "amount_cents": 890}),
            )
            ids = dict(self.sql("SELECT submitted_by,id FROM expenses"))
            first, second = ids["alex"], ids["jo"]
            self.paired(
                "categorize",
                ("alex", {"expense_id": first, "category": "Travel"}),
                ("jo", {"expense_id": second, "category": "Supplies"}),
            )
            self.assertEqual(
                self.send("jo", "categorize", expense_id=first, category="Meals"), 403
            )
            self.assertEqual(self.send("pat", "authorize", expense_id=first), 403)
            self.assertEqual(
                self.send("max", "authorize", expense_id=first, _actor="lee"), 400
            )
            statuses = self.paired(
                "authorize",
                ("max", {"expense_id": first}),
                ("lee", {"expense_id": first}),
                (303, 403),
            )
            approved = ("max", "lee")[statuses.index(303)]
            self.assertEqual(
                self.sql("""SELECT submitted_by,purpose,amount_cents,category,approved_by FROM expenses
                    JOIN filing ON expenses.id=filing.expense_id ORDER BY submitted_by"""),
                [
                    ("alex", "Rail", 3100, "Travel", approved),
                    ("jo", "Paper", 890, "Supplies", None),
                ],
            )
            self.assertEqual(self.sql("PRAGMA integrity_check"), [("ok",)])
            for user, visible, hidden in (
                ("alex", "Rail", "Paper"),
                ("jo", "Paper", "Rail"),
            ):
                page = self.page(user)
                expect(page.locator("tbody")).to_contain_text(visible)
                expect(page.locator("tbody")).not_to_contain_text(hidden)

    def test_refuse_concurrent_reclassification_then_review_current_value(self):
        with self.run_app():
            self.assertEqual(
                self.send("alex", "record", purpose="Materials", amount_cents=935), 303
            )
            self.paired(
                "categorize",
                ("alex", {"expense_id": 1, "category": "Meals"}),
                ("alex", {"expense_id": 1, "category": "Supplies"}),
                (303, 400),
            )
            [(number, current, revision)] = self.sql("SELECT * FROM filing")
            self.assertEqual(revision, 1)
            self.assertIn(current, ("Meals", "Supplies"))
            page = self.page("alex")
            filing = page.locator('[data-hug-form="categorize"]')
            filing.locator('[name="expense_id"]').fill(str(number))
            filing.locator('[name="category"]').select_option("Travel")
            change = filing.get_by_role("button", name="Set category")
            change.press("Enter")
            version = filing.locator('[name="filing_revision"]')
            expect(version).to_have_attribute("aria-invalid", "true")
            expect(filing).to_contain_text("Filing changed")
            page.get_by_role("button", name="Show report").press("Enter")
            expect(page.locator('[data-hug-form="report"] pre')).to_contain_text(
                f"{current} · Filing revision 1"
            )
            version.fill("1")
            change.press("Enter")
            expect(filing).to_contain_text("Filed expense 1 under Travel.")
            self.assertEqual(self.sql("SELECT * FROM filing"), [(1, "Travel", 2)])

    def test_legacy_filing_and_stale_revision_after_a_round_trip(self):
        with self.run_app():
            self.assertEqual(
                self.send("alex", "record", purpose="Rail", amount_cents=1400), 303
            )
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("""CREATE TABLE filing (
                    expense_id INTEGER PRIMARY KEY REFERENCES expenses(id),
                    category TEXT NOT NULL CHECK (category IN ('Meals','Supplies','Travel'))
                )""")
                db.execute("INSERT INTO filing VALUES (1, 'Travel')")
            page = self.page("alex")
            report = page.get_by_role("button", name="Show report")
            details = page.locator('[data-hug-form="report"] pre')
            report.press("Enter")
            expect(details).to_contain_text(
                "Travel · Filing revision 1 · 1,400 cents · Rail"
            )
            filing = page.locator('[data-hug-form="categorize"]')
            filing.locator('[name="expense_id"]').fill("1")
            filing.locator('[name="category"]').select_option("Supplies")
            version = filing.locator('[name="filing_revision"]')
            version.fill("1")

            def change(user, revision, category):
                return self.send(
                    user,
                    "categorize",
                    expense_id=1,
                    category=category,
                    filing_revision=revision,
                )

            self.assertEqual(change("alex", 1, "Meals"), 303)
            self.assertEqual(change("alex", 2, "Travel"), 303)
            # The category on screen matches again. The revision no longer does.
            filing.get_by_role("button", name="Set category").press("Enter")
            expect(version).to_have_attribute("aria-invalid", "true")
            expect(version).to_have_value("1")
            expect(filing).to_contain_text("Filing changed")
            for bad in (-1, 0, 4, "other"):
                self.assertEqual(change("alex", bad, "Supplies"), 400)
            self.assertEqual(change("jo", 3, "Supplies"), 403)
            self.assertEqual(change("pat", -1, "Meals"), 403)
            self.assertEqual(self.sql("SELECT * FROM filing"), [(1, "Travel", 3)])
        with self.run_app():
            page = self.page("alex")
            page.get_by_role("button", name="Show report").press("Enter")
            expect(page.locator('[data-hug-form="report"] pre')).to_contain_text(
                "Travel · Filing revision 3"
            )
            self.assertEqual(change("alex", 3, "Supplies"), 303)
            self.assertEqual(self.sql("SELECT * FROM filing"), [(1, "Supplies", 4)])

    def test_race_for_the_last_cent_and_detect_an_inconsistent_ledger(self):
        with self.run_app():
            self.assertEqual(
                self.send(
                    "alex", "record", purpose="Materials", amount_cents=2**63 - 2
                ),
                303,
            )
            page = self.page("alex")
            self.paired(
                "record",
                ("alex", {"purpose": "Coffee", "amount_cents": 1}),
                ("alex", {"purpose": "Tea", "amount_cents": 1}),
                (303, 400),
            )
            self.record(page, "Taxi", 1)
            expect(page.locator('[name="amount_cents"]')).to_have_attribute(
                "aria-invalid", "true"
            )
            expect(page.locator('[data-hug-form="record"]')).to_contain_text(
                "exceed your account limit"
            )
            self.assertEqual(
                self.sql("SELECT COUNT(*), SUM(amount_cents) FROM expenses"),
                [(2, 2**63 - 1)],
            )
            # An already inconsistent ledger is not bad form input.
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute(
                    "INSERT INTO expenses (team,submitted_by,purpose,amount_cents) VALUES ('studio','alex','Older data',1)"
                )
            self.assertEqual(
                self.send("alex", "record", purpose="Unknown", amount_cents=1), 500
            )
            self.assertEqual(self.sql("SELECT COUNT(*) FROM expenses"), [(3,)])

    def page(self, user, *, lost=None):
        context = self.enterContext(self.browser.new_context(service_workers="block"))
        base = "http://" + self.host.netloc + "/"
        auth = self.headers(user)

        def local(route):
            req = route.request
            if not req.url.startswith(base):
                return route.abort()
            headers = req.headers | auth
            if lost is not None and req.method == "POST" and not lost:
                result = route.fetch(headers=headers, max_redirects=0)
                lost.append(result.status)
                result.dispose()
                return route.abort()
            return route.continue_(headers=headers)

        context.route("**/*", local)
        page = context.new_page()
        page.set_default_timeout(6000)
        self.assertEqual(page.goto(base).status, 200)
        body = page.content()
        self.assertNotIn('name="_actor"', body)
        self.assertFalse(any(token in body for token in self.tokens.values()))
        return page

    def record(self, page, purpose, amount):
        page.locator('[name="purpose"]').fill(purpose)
        page.locator('[name="amount_cents"]').fill(str(amount))
        page.get_by_role("button", name="Record expense").press("Enter")

    def test_rollback_check_before_retry_and_lost_confirmation(self):
        self.edit()
        query = "SELECT submitted_by,purpose,amount_cents FROM expenses ORDER BY id"
        with self.run_app():
            lost = []
            alex = self.page("alex", lost=lost)
            jo = self.page("jo")
            expect(alex.locator("h1")).to_have_text("My studio expenses")
            self.sql("""CREATE TRIGGER outage AFTER INSERT ON expenses
                     BEGIN SELECT RAISE(ABORT,'private database error'); END""")
            with jo.expect_response(lambda r: r.request.method == "POST") as failed:
                self.record(jo, "Paper", 890)
            self.assertEqual(failed.value.status, 500)
            error = jo.get_by_role("region", name="Check your submission")
            expect(error).to_contain_text("Check the outcome before submitting again.")
            expect(error).to_be_focused()
            self.assertNotIn("private database error", jo.content())
            self.assertEqual(self.sql(query), [])
            with jo.expect_response(lambda r: r.request.method == "GET") as refresh:
                jo.get_by_role("link", name="Refresh").press("Enter")
            self.assertEqual(refresh.value.status, 200)
            expect(jo.get_by_text("No entries yet.")).to_be_visible()
            expect(jo.locator('[name="purpose"]')).to_have_value("Paper")
            expect(jo.locator('[name="amount_cents"]')).to_have_value("890")
            self.sql("DROP TRIGGER outage")
            jo.get_by_role("button", name="Record expense").press("Enter")
            expect(jo.locator("tbody")).to_contain_text("Paper")
            expect(jo.locator('[name="purpose"]')).to_have_value("")

            self.record(alex, "Rail", 3100)
            expect(alex.get_by_text("Could not confirm submission.")).to_be_focused()
            self.assertEqual(lost, [303])
            alex.get_by_role("link", name="Refresh").press("Enter")
            expect(alex.locator("tbody")).to_contain_text("Rail")
            expect(alex.locator("tbody")).not_to_contain_text("Paper")
            expect(alex.locator('[name="purpose"]')).to_have_value("Rail")
            expected = [("jo", "Paper", 890), ("alex", "Rail", 3100)]
            self.assertEqual(self.sql(query), expected)
            old = self.headers("alex")
        with self.run_app():
            request(self.host, "/", headers=old, status=403)
            fresh = self.page("alex")
            fresh.get_by_role("button", name="Show report").press("Enter")
            report = fresh.locator('[data-hug-form="report"] pre')
            expect(report).to_contain_text("3,100 cents")
            expect(report).to_contain_text("Showing 1 of 1")
            expect(report).not_to_contain_text("Paper")
            self.assertEqual(self.sql(query), expected)

    def test_retry_same_receipt_after_lost_confirmation_and_restart(self):
        self.install(receipt_project())
        self.edit()
        fare = {
            "receipt_reference": "rail-042",
            "purpose": "Studio visit",
            "amount_cents": 3100,
        }
        with self.run_app():
            lost = []
            page = self.page("alex", lost=lost)
            posts = []
            page.on(
                "request",
                lambda r: posts.append(r.method) if r.method == "POST" else None,
            )
            expect(
                page.get_by_text("Use one reference per receipt.", exact=False)
            ).to_be_visible()
            form = page.locator('[data-hug-form="record"]')
            reference = form.locator('[name="receipt_reference"]')
            reference.fill(fare["receipt_reference"])
            self.record(page, fare["purpose"], fare["amount_cents"])
            expect(page.get_by_text("Could not confirm submission.")).to_be_focused()
            self.assertEqual(lost, [303])
            for name, value in fare.items():
                expect(form.locator(f'[name="{name}"]')).to_have_value(str(value))
            self.assertEqual(
                self.sql("SELECT id, receipt_reference, amount_cents FROM expenses"),
                [(1, "RAIL-042", 3100)],
            )

            # Confirm that only the employee's second keypress sends another POST.
            self.assertEqual(posts, ["POST"])
            page.get_by_role("button", name="Record expense").press("Enter")
            expect(form).to_contain_text(
                "Already recorded as expense 1. No new expense was added."
            )
            self.assertEqual(posts, ["POST", "POST"])
            expect(reference).to_be_focused()
            for name in fare:
                expect(form.locator(f'[name="{name}"]')).to_have_value("")
            expect(page.locator("tbody tr")).to_have_count(1)
            expect(page.locator("tbody")).to_contain_text("RAIL-042")
            self.assertEqual(
                self.send("alex", "categorize", expense_id=1, category="Travel"), 303
            )
            self.assertEqual(self.send("max", "authorize", expense_id=1), 303)
            # The first fare will no longer appear on the personal page.
            for i in range(20):
                self.assertEqual(
                    self.send(
                        "alex",
                        "record",
                        receipt_reference=f"BUS-{i}",
                        purpose="Bus",
                        amount_cents=250,
                    ),
                    303,
                )
            old = self.headers("alex")
        with self.run_app():
            request(self.host, "/", headers=old, status=403)
            fresh = self.page("alex")
            expect(fresh.locator("tbody tr")).to_have_count(20)
            expect(fresh.locator("tbody")).not_to_contain_text("RAIL-042")
            form = fresh.locator('[data-hug-form="record"]')
            reference = form.locator('[name="receipt_reference"]')
            reference.fill(" RAIL-042 ")
            self.record(fresh, "Studio visit", 3100)
            expect(form).to_contain_text("Already recorded as expense 1.")
            reference.fill("RAIL-042")
            self.record(fresh, "Studio visit", 3101)
            expect(reference).to_have_attribute("aria-invalid", "true")
            expect(form).to_contain_text("This receipt has different details.")
            expect(reference).to_have_value("RAIL-042")
            expect(form.locator('[name="amount_cents"]')).to_have_value("3101")
            self.assertEqual(
                self.send("alex", "record", **(fare | {"purpose": "Other"})), 400
            )
            self.assertEqual(
                self.sql(
                    "SELECT id, receipt_reference, purpose, amount_cents, approved_by FROM expenses WHERE id=1"
                ),
                [(1, "RAIL-042", "Studio visit", 3100, "max")],
            )
            self.assertEqual(
                self.sql("SELECT COUNT(*), SUM(amount_cents) FROM expenses"),
                [(21, 8100)],
            )
            self.assertEqual(self.sql("SELECT * FROM filing"), [(1, "Travel", 1)])

    def test_receipt_races_and_separate_accounts(self):
        self.install(receipt_project())
        with self.run_app():
            fare = {"receipt_reference": "T-802", "purpose": "Bus", "amount_cents": 450}
            self.assertEqual(self.send("alex", "record", _actor="jo", **fare), 400)
            for ref in ("", "  ", "T 802", "A" * 49):
                self.assertEqual(
                    self.send("alex", "record", **(fare | {"receipt_reference": ref})),
                    400,
                )
            self.assertEqual(self.sql("SELECT * FROM expenses"), [])
            self.paired("record", ("alex", fare), ("alex", fare))
            self.assertEqual(
                self.sql("SELECT id, amount_cents FROM expenses"), [(1, 450)]
            )
            first = {
                "receipt_reference": "P-109",
                "purpose": "Print",
                "amount_cents": 600,
            }
            second = first | {"amount_cents": 660}
            statuses = self.paired(
                "record", ("alex", first), ("alex", second), (303, 400)
            )
            winner = (first, second)[statuses.index(303)]
            self.assertEqual(self.send("alex", "record", **winner), 303)
            # Same reference and team, different account. Either can retry.
            paper = fare | {"purpose": "Paper", "amount_cents": 890}
            self.paired("record", ("alex", fare), ("jo", paper))
            self.assertEqual(self.send("jo", "record", **paper), 303)
            self.assertEqual(
                self.sql(
                    "SELECT submitted_by, receipt_reference, purpose, amount_cents FROM expenses ORDER BY id"
                ),
                [
                    ("alex", "T-802", "Bus", 450),
                    ("alex", "P-109", "Print", winner["amount_cents"]),
                    ("jo", "T-802", "Paper", 890),
                ],
            )
            page = self.page("jo")
            expect(page.locator("tbody tr")).to_have_count(1)
            expect(page.locator("tbody")).to_contain_text("Paper")
            expect(page.locator("tbody")).not_to_contain_text("Bus")
            reviewer, _ = request(self.host, "/review", headers=self.headers("max"))
            self.assertIn("Bus", reviewer)
            self.assertNotIn("T-802", reviewer)
            self.assertNotIn("P-109", reviewer)

    def test_receipt_rollback_then_retry_at_account_limit(self):
        self.install(receipt_project())
        with self.run_app():
            paper = {
                "receipt_reference": "P-55",
                "purpose": "Paper",
                "amount_cents": 890,
            }
            self.assertEqual(
                self.send(
                    "jo",
                    "record",
                    receipt_reference="B-2",
                    purpose="Opening balance",
                    amount_cents=2**63 - 1 - paper["amount_cents"],
                ),
                303,
            )
            for fault in (
                "AFTER INSERT ON expenses BEGIN SELECT RAISE(ABORT, 'private database error'); END",
                "BEFORE INSERT ON expenses BEGIN SELECT RAISE(IGNORE); END",
            ):
                self.sql(f"CREATE TRIGGER outage {fault}")
                self.assertEqual(self.send("jo", "record", **paper), 500)
                self.assertEqual(
                    self.sql("SELECT receipt_reference FROM expenses"), [("B-2",)]
                )
                self.sql("DROP TRIGGER outage")
        with self.run_app():
            self.assertEqual(self.send("jo", "record", **paper), 303)
            self.assertEqual(self.send("jo", "record", **paper), 303)
            self.assertEqual(
                self.send("jo", "record", **(paper | {"receipt_reference": "P-56"})),
                400,
            )
            self.assertEqual(
                self.sql("SELECT COUNT(*), SUM(amount_cents) FROM expenses"),
                [(2, 2**63 - 1)],
            )
            self.assertEqual(self.sql("PRAGMA integrity_check"), [("ok",)])


if __name__ == "__main__":
    unittest.main()
