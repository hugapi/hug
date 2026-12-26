"""A scripted local rehearsal, with three synthetic accounts and no real users."""

import json
import os
import re
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

APP = (HERE / "triage.py").read_bytes()
DESK = (HERE / "desk.py").read_bytes()
TITLE = "Lobby display does not wake"
CONTACT = "lin@example.org"
EDITED = APP.replace(b'"My reports"', b'"Your reports"')


class Triage(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Issue desk "))
        )
        self.app = self.root / "triage.py"
        self.desk = self.root / "desk.py"
        self.app.write_bytes(APP)
        self.desk.write_bytes(DESK)
        self.tokens = {name: secrets.token_hex(32) for name in ("lin", "sam", "ada")}

    def edit(self):
        # This marker belongs only to the editor copy. Never run unexpected bytes.
        marked = DESK + b'\nPath("imported").touch()\n'
        self.desk.write_bytes(marked)
        with server(
            self.root, HUG, "design", "triage.py", "--no-open", python=sys.executable
        ) as service:
            targets = api(service, "project")["targets"]
            self.assertEqual([t["name"] for t in targets], ["reports", "triage"])
            for target, (provider, controls) in enumerate(
                (("reporter", ["submit", "mine"]), ("reviewer", ["queue", "update"]))
            ):
                page = api(service, "open", target=target)
                self.assertEqual(page["actor"]["name"], provider)
                self.assertEqual(page["actor"]["path"], "desk.py")
                self.assertEqual([c["target"] for c in page["controls"]], controls)
                self.assertTrue(all(c["receives_actor"] for c in page["controls"]))
                for hidden in ("<form", "<script", "TRIAGE_TRIAL_", TITLE, CONTACT):
                    self.assertNotIn(hidden, json.dumps(page))
                if target == 0:
                    draft = {
                        "target": target,
                        "revision": page["revision"],
                        "actor": {"name": provider, "path": "desk.py"},
                        "edits": [{"op": "text", "path": [0], "value": "Your reports"}],
                    }
                    review = api(service, "layout", mode="review", **draft)
                    self.assertIn("Your reports", review["diff"])
                    self.assertEqual(self.app.read_bytes(), APP)
                    api(
                        service, "layout", mode="save", digest=review["digest"], **draft
                    )
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()},
            {"triage.py": EDITED, "desk.py": marked},
        )
        self.desk.write_bytes(DESK)

    def launch(self, expected):
        self.assertEqual(self.app.read_bytes(), expected)
        self.assertEqual(self.desk.read_bytes(), DESK)
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        values = {
            "TRIAGE_TRIAL_" + name.upper(): token for name, token in self.tokens.items()
        }
        with patch.dict(os.environ, values):
            self.host = self.enterContext(
                server(self.root, worker, "dev", "triage.py", python=RUNTIME)
            )
        self.base = "http://" + self.host.netloc

    def headers(self, user):
        return {"Authorization": "Bearer " + self.tokens[user]}

    def page(self, browser, user, path):
        context = self.enterContext(
            browser.new_context(
                service_workers="block", viewport={"width": 860, "height": 880}
            )
        )

        def local(route):
            if not route.request.url.startswith(self.base + "/"):
                return route.abort()
            route.continue_(headers=route.request.headers | self.headers(user))

        context.route("**/*", local)
        page = context.new_page()
        page.set_default_timeout(3500)
        self.assertEqual(page.goto(self.base + path).status, 200)
        return page

    def test_reporter_and_review_queue_follow_the_same_issue_without_private_contact(
        self,
    ):
        self.edit()
        self.launch(EDITED)
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch()
        self.addCleanup(browser.close)
        lin = self.page(browser, "lin", "/")
        sam = self.page(browser, "sam", "/")
        ada = self.page(browser, "ada", "/triage")
        expect(lin.get_by_role("heading", name="Your reports")).to_be_visible()
        expect(ada.get_by_role("heading", name="Review queue")).to_be_visible()
        title = lin.locator('[name="title"]')
        contact = lin.locator('[name="contact"]')
        title.fill(TITLE)
        contact.fill(CONTACT)
        lin.get_by_role("button", name="Open report").press("Enter")
        expect(lin.get_by_text("Report 1 opened.", exact=True)).to_be_visible()
        expect(lin.locator("tbody")).to_contain_text(TITLE)
        expect(title).to_have_value("")
        expect(contact).to_have_value("")
        expect(title).to_be_focused()
        sam.reload()
        self.assertNotIn(TITLE, sam.content())
        ada.reload()
        row = ada.locator("tbody tr")
        expect(row.locator("td")).to_have_text(["1", TITLE, "open", "1"])
        for user in (lin, sam, ada):
            self.assertNotIn(CONTACT, user.content())
            self.assertNotIn('name="_actor"', user.content())

        # Two sessions see revision 1. Only the first decision may apply.
        second = self.page(browser, "ada", "/triage")
        expect(second.locator("tbody td")).to_have_text(["1", TITLE, "open", "1"])

        def change(reviewer, revision, status):
            reviewer.locator('[name="number"]').fill("1")
            reviewer.locator('[name="revision"]').fill(str(revision))
            reviewer.locator('select[name="status"]').select_option(status)
            reviewer.get_by_role("button", name="Update status").press("Enter")

        change(ada, 1, "investigating")
        expect(row.locator("td")).to_have_text(["1", TITLE, "investigating", "2"])
        change(second, 1, "resolved")
        expect(
            second.get_by_text(
                "No change. Use the latest revision shown in the queue.", exact=True
            )
        ).to_be_visible()
        expect(second.locator("tbody td")).to_have_text(
            ["1", TITLE, "investigating", "2"]
        )
        self.assertNotIn(CONTACT, second.content())
        change(ada, 2, "resolved")
        expect(row.locator("td")).to_have_text(["1", TITLE, "resolved", "3"])
        lin.reload()
        expect(lin.locator("tbody td")).to_have_text(["1", TITLE, "resolved", "3"])
        self.assertNotIn(CONTACT, lin.content())
        self.assertNotIn(CONTACT, ada.content())
        (self.root / "review-paused").touch()
        self.assertEqual(ada.reload().status, 403)
        self.assertNotIn(TITLE, ada.content())
        self.assertEqual(lin.reload().status, 200)

    def test_deny_cross_role_access_and_forged_inputs_and_recheck_an_open_form(self):
        self.launch(APP)
        for path, user in (
            ("/", None),
            ("/triage", None),
            ("/", "ada"),
            ("/triage", "lin"),
        ):
            headers = self.headers(user) if user else {}
            request(self.host, path, headers=headers, status=403)

        def session(user, path):
            headers = self.headers(user)
            html, cookie = request(self.host, path, headers=headers)
            fields = dict(
                re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
            )
            self.assertIn("_hug_csrf", fields)
            return fields, headers | {
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": cookie.split(";")[0],
            }

        new, lin = session("lin", "/")
        fields = new | {"title": TITLE, "contact": CONTACT}
        for extra in (
            {"contact": "not-an-email"},
            {"_actor": "ada"},
            {"status": "resolved"},
        ):
            request(self.host, "/", urlencode(fields | extra), lin, 400)
        self.assertNotIn(
            TITLE, request(self.host, "/triage", headers=self.headers("ada"))[0]
        )
        request(self.host, "/", urlencode(fields), lin, 303)
        edit, ada = session("ada", "/triage")
        values = edit | {"number": 1, "revision": 1, "status": "resolved"}
        request(
            self.host, "/triage", urlencode(values | {"status": "erased"}), ada, 400
        )
        request(self.host, "/triage", urlencode(values), ada | self.headers("lin"), 403)
        (self.root / "review-paused").touch()
        request(self.host, "/triage", urlencode(values), ada, 403)
        request(
            self.host, "/triage", headers=ada | {"X-Hug-Table": "queue"}, status=403
        )
        mine = request(self.host, headers=lin | {"X-Hug-Table": "mine"})[0]
        self.assertIn(TITLE, mine)
        self.assertNotIn("resolved", mine)
        self.assertNotIn(CONTACT, mine)


if __name__ == "__main__":
    unittest.main()
