"""Create both role-specific pages from functions. Exercise the result with Hug alone."""

import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_runtime import HUG, SUFFIX, request, server

# Add a keyword-only choice to the temporary project, keeping the queue's
# reviewer check and projection. The edit form independently accepts "status".
DESK = (
    (HERE / "desk.py").read_bytes()
    + b"""

def worklist(
    *,
    _actor: str,
    status: Literal["open", "investigating", "resolved", "all"] = "open",
):
    return [
        row
        for row in queue(_actor=_actor)
        if status == "all" or row["status"] == status
    ]
"""
)
MARKER = b'\nPath("imported").touch()\n'
PAGES = b"""import hug
from desk import mine, reporter, submit
from desk import reviewer, update, worklist


@hug.page("/", provide={"_actor": reporter})
def reports(*, _actor):
    submit_form = hug.form(
        submit,
        button="Open report",
        clear_on_success=["title", "contact"],
        focus_on_success="title",
    )
    return hug.column(
        hug.heading("My reports"),
        submit_form,
        hug.table(
            mine,
            columns=["number", "title", "status", "revision"],
            page_size=20,
            refresh_on=submit_form.success,
        ),
    )


@hug.page("/triage", provide={"_actor": reviewer})
def triage(*, _actor):
    update_form = hug.form(update, button="Update status")
    return hug.column(
        hug.heading("Review queue"),
        hug.text("Missing a row? Choose all, apply and check its revision."),
        update_form,
        hug.table(
            worklist,
            columns=["number", "title", "status", "revision"],
            page_size=20,
            refresh_on=update_form.success,
            filters=["status"],
        ),
    )
"""
TITLE = "Lobby display does not wake"
SECOND = "Wheelchair lift is out of service"
CONTACT = "lin@example.org"


class IssueDesk(unittest.TestCase):
    def setUp(self):
        self.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        self.hug = Path(self.worker).with_name("hug" + SUFFIX)
        if self.hug.read_bytes() != HUG.read_bytes() or Path(
            self.worker
        ).parent.samefile(HUG.parent):
            raise RuntimeError("Install matching Hug wheels in separate environments.")
        subprocess.run(
            [
                self.worker,
                "-IBc",
                "from importlib.util import find_spec; assert find_spec('hug_designer') is None",
            ],
            check=True,
        )
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Issue desk "))
        )
        self.app = self.root / "app.py"
        self.desk = self.root / "desk.py"
        self.desk.write_bytes(DESK + MARKER)
        driver = self.enterContext(sync_playwright())
        engine = getattr(driver, os.getenv("GUIBUILDER_BROWSER", "chromium"))
        self.browser = self.enterContext(engine.launch())

    def create(self):
        with (
            server(
                self.root, HUG, "design", ".", "--no-open", python=sys.executable
            ) as editor,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(5000)
            page.goto(editor.geturl())
            dialog = page.get_by_role("dialog")

            def press(label):
                page.get_by_role("button", name=label, exact=True).press("Enter")

            def draft(name, route, heading, provider, action, caption, reader):
                dialog.get_by_label("Page function").fill(name)
                dialog.get_by_label("Route", exact=True).fill(route)
                dialog.get_by_label("Page heading").fill(heading)
                access = dialog.get_by_label("Page access")
                label = access.locator("option").filter(
                    has_text=provider + " · desk.py:"
                )
                access.select_option(label=label.inner_text())
                press("Create draft")
                if action == "update":
                    press("Add text")
                    page.get_by_label("Text", exact=True).fill(
                        "Missing a row? Choose all, apply and check its revision."
                    )
                search = page.get_by_label("Search components")
                search.fill(action)
                press("Add form · " + action + " in desk.py")
                page.get_by_label("Button caption").fill(caption)
                if action == "submit":
                    for field in ("title", "contact"):
                        page.get_by_role("checkbox", name=field, exact=True).press(
                            "Space"
                        )
                    page.get_by_label("Focus on success").select_option("title")
                search.fill(reader)
                press("Add table · " + reader + " in desk.py")
                dialog.get_by_label("Public columns").fill(
                    "number, title, status, revision"
                )
                press("Add table")
                page.get_by_label("Refresh after").select_option(action + "_form")
                if reader == "worklist":
                    choice = page.get_by_role("checkbox", name="status", exact=True)
                    expect(choice).not_to_be_checked()
                    choice.press("Space")
                preview = page.frame_locator("#preview")
                expect(preview.locator("body")).to_contain_text(heading)
                expect(preview.locator("form,script,select:enabled")).to_have_count(0)
                expect(preview.locator("body")).not_to_contain_text("_actor")
                before = self.app.read_bytes() if self.app.exists() else None
                page.keyboard.press("Control+s")
                diff = dialog.locator("pre")
                expect(diff).to_contain_text('provide={"_actor": ' + provider + "}")
                expect(diff).to_contain_text("refresh_on=" + action + "_form.success")
                if reader == "worklist":
                    expect(diff).to_contain_text("filters=")
                    expect(dialog).to_contain_text("Visitors")
                expect(diff).not_to_contain_text("_contact")
                self.assertEqual(
                    before, self.app.read_bytes() if self.app.exists() else None
                )
                expect(page.get_by_role("button", name="Save changes")).to_be_disabled()
                dialog.get_by_role("checkbox").press("Space")
                press("Save changes")
                expect(page.locator("#function")).to_have_text(name)
                expect(page.locator("#properties")).to_contain_text(provider)

            dialog.get_by_role("button", name="New page").press("Enter")
            draft(
                "reports",
                "/",
                "My reports",
                "reporter",
                "submit",
                "Open report",
                "mine",
            )
            press("Manage page")
            press("Add page to this file")
            draft(
                "triage",
                "/triage",
                "Review queue",
                "reviewer",
                "update",
                "Update status",
                "worklist",
            )

        self.assertEqual(self.app.read_bytes(), PAGES)
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()},
            {"app.py": PAGES, "desk.py": DESK + MARKER},
        )
        self.desk.write_bytes(DESK)

    def launch(self):
        self.tokens = {name: secrets.token_hex(32) for name in ("lin", "sam", "ada")}
        values = {"TRIAGE_TRIAL_" + k.upper(): v for k, v in self.tokens.items()}
        with patch.dict(os.environ, values):
            self.host = self.enterContext(
                server(self.root, self.hug, "dev", "app.py", python=self.worker)
            )
        self.base = "http://" + self.host.netloc

    def headers(self, user):
        return {"Authorization": "Bearer " + self.tokens[user]}

    def visit(self, user, *, scripts=True):
        context = self.enterContext(
            self.browser.new_context(
                service_workers="block", java_script_enabled=scripts
            )
        )

        def local(route):
            if not route.request.url.startswith(self.base + "/"):
                return route.abort()
            route.continue_(headers=route.request.headers | self.headers(user))

        context.route("**/*", local)
        page = context.new_page()
        page.set_default_timeout(5000)
        self.assertEqual(
            page.goto(self.base + ("/triage" if user == "ada" else "/")).status, 200
        )
        self.assertNotIn('name="_actor"', page.content())
        return page

    def click(self, page, name, status=303):
        with page.expect_response(lambda r: r.request.method == "POST") as response:
            page.get_by_role("button", name=name, exact=True).press("Enter")
        self.assertEqual(response.value.status, status)

    def test_two_reporters_two_reviewer_sessions_and_role_withdrawal(self):
        self.create()
        self.launch()

        for path, user in (("/", None), ("/triage", "lin"), ("/", "ada")):
            request(
                self.host, path, headers=self.headers(user) if user else {}, status=403
            )
        for key in (
            "status=hidden",
            "_actor=ada",
            "status=open&filter.worklist.status=all",
        ):
            request(
                self.host,
                "/triage?filter.worklist." + key,
                headers=self.headers("ada"),
                status=400,
            )

        def report(user, title, contact, number):
            page = self.visit(user)
            page.locator('[name="title"]').fill(title)
            page.locator('[name="contact"]').fill(contact)
            self.click(page, "Open report")
            expect(page.locator("tbody td")).to_have_text(
                [str(number), title, "open", "1"]
            )
            expect(page.locator('[name="title"]')).to_be_focused()
            expect(page.locator('[name="contact"]')).to_have_value("")
            return page

        lin = report("lin", TITLE, CONTACT, 1)
        sam = report("sam", SECOND, "sam@example.org", 2)
        self.assertNotIn(TITLE, sam.content())
        lin.reload()
        self.assertNotIn(SECOND, lin.content())

        ada = self.visit("ada")
        other = self.visit("ada")
        for page in (ada, other):
            expect(page.locator("tbody tr")).to_have_count(2)
            self.assertNotIn(CONTACT, page.content())
            self.assertNotIn("sam@example.org", page.content())

        def prepare(page, revision, status):
            page.locator('[name="number"]').fill("1")
            page.locator('[name="revision"]').fill(str(revision))
            page.locator('select[name="status"]').select_option(status)

        def apply(page, choice):
            page.locator('[name="filter.worklist.status"]').select_option(choice)
            page.get_by_role("button", name="Apply", exact=True).press("Enter")
            expect(page).to_have_url(
                self.base + "/triage?filter.worklist.status=" + choice
            )

        # Applying a reader choice must not submit or clear the unfinished update.
        prepare(ada, 1, "investigating")
        prepare(other, 1, "resolved")
        apply(ada, "open")
        expect(ada.locator('[name="number"]')).to_have_value("1")
        expect(ada.locator('[name="revision"]')).to_have_value("1")
        expect(ada.locator('select[name="status"]')).to_have_value("investigating")
        self.click(ada, "Update status")
        expect(ada.locator("tbody td")).to_have_text(["2", SECOND, "open", "1"])
        self.click(other, "Update status")
        expect(
            other.get_by_text(
                "No change. Use the latest revision shown in the queue.", exact=True
            )
        ).to_be_visible()
        expect(other.locator("tbody td")).to_have_text(["2", SECOND, "open", "1"])

        expect(
            other.get_by_text(
                "Missing a row? Choose all, apply and check its revision.", exact=True
            )
        ).to_be_visible()
        apply(other, "all")
        expect(other.locator("tbody td")).to_have_text(
            ["1", TITLE, "investigating", "2", "2", SECOND, "open", "1"]
        )
        apply(ada, "investigating")
        expect(ada.locator("tbody td")).to_have_text(["1", TITLE, "investigating", "2"])
        prepare(other, 2, "resolved")
        self.click(other, "Update status")
        expect(other.locator("tbody td")).to_have_text(
            ["1", TITLE, "resolved", "3", "2", SECOND, "open", "1"]
        )
        ada.get_by_role("link", name="Refresh", exact=True).press("Enter")
        expect(ada.locator("tbody tr")).to_have_count(0)
        native = self.visit("ada", scripts=False)
        apply(native, "resolved")
        expect(native.locator("tbody td")).to_have_text(["1", TITLE, "resolved", "3"])
        self.assertNotIn(CONTACT, native.content())

        prepare(other, 3, "investigating")
        (self.root / "review-paused").touch()
        self.click(other, "Update status", 403)
        expect(
            other.get_by_text(
                "Form unavailable. Check the outcome before submitting again.",
                exact=True,
            )
        ).to_be_focused()
        expect(other.locator("table")).to_have_count(0)
        self.assertNotIn(TITLE, other.content())
        self.assertNotIn(SECOND, other.content())
        self.assertEqual(native.reload().status, 403)
        request(
            self.host,
            "/triage?filter.worklist.status=resolved",
            headers=self.headers("ada") | {"X-Hug-Table": "worklist"},
            status=403,
        )
        self.assertEqual(lin.reload().status, 200)
        expect(lin.locator("tbody td")).to_have_text(["1", TITLE, "resolved", "3"])
        self.assertEqual(sam.reload().status, 200)
        expect(sam.locator("tbody td")).to_have_text(["2", SECOND, "open", "1"])


if __name__ == "__main__":
    unittest.main()
