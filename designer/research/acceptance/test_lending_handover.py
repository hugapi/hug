"""Keep the live shelf connected while adding a shared manual handover list."""

import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import test_manage_runtime
from test_library import runtime
from test_runtime import HUG, SUFFIX, api, server

ORIGINAL = (HERE / "library.py").read_bytes().replace(b"\r\n", b"\n")
HANDOVER = b"""def outstanding():
    return [{"tool": item.tool} for item in shelf() if item.status == "On loan"]


def handover(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(outstanding, key="pending", columns=["tool"]),
    )


"""
# Two new layout levels on the way to each action. Both event targets stay put.
PRIVATE = (
    ORIGINAL.replace(b'@hug.page("/")', HANDOVER + b'@hug.page("/")')
    .replace(b"            loan,\n", b"            hug.column(hug.row(loan)),\n")
    .replace(b"        handoff,\n", b"        hug.column(hug.row(handoff)),\n")
)
# No edits to the original helper body. Make only its inputs explicit.
READY = (
    PRIVATE.replace(
        b"def _desk_note(title, instructions):",
        b"def desk_note(*, title: str, instructions: str):",
    )
    .replace(b'_desk_note(\n                "', b'desk_note(\n                title="')
    .replace(b'"Check the number', b'instructions="Check the number')
    .replace(b'"Set the tool aside', b'instructions="Set the tool aside')
)
ADVICE = b"Keep the loan open. Ask the desk lead to find the original slip."
TITLE = "Shift snapshot. Refresh before counting."
RETURN_TITLE = "Return snapshot. Refresh before counting."
CALL = f'        handover(title="{TITLE}"),\n'.encode()
FIRST = READY.replace(b"    )\n\n\ndef desk_note", CALL + b"    )\n\n\ndef desk_note")
BOTH = FIRST.removesuffix(b"    )\n") + CALL + b"    )\n"
NOTED = BOTH.replace(
    b"Set the tool aside for the desk lead. Leave the loan open.", ADVICE
)
FINAL = (
    NOTED.removesuffix(CALL + b"    )\n")
    + CALL.replace(TITLE.encode(), RETURN_TITLE.encode())
    + b"    )\n"
)
MARKER = b'\nopen("imported", "w").close()\n'
INSERT = {
    "kind": "insert_section",
    "section": "handover",
    "arguments": {"title": TITLE},
    "parent": [],
    "index": 4,
}
NOTICE = {
    "kind": "set_section_argument",
    "path": [1, 1],
    "parameter": "instructions",
    "value": ADVICE.decode(),
}
RETITLE = {
    "kind": "set_section_argument",
    "path": [4],
    "parameter": "title",
    "value": RETURN_TITLE,
}
TOOL = "Fruit picker"


class Handover(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Tool handover "))
        )
        self.source = self.root / "library.py"
        self.db = self.root / "loans.sqlite3"
        self.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        self.hug = Path(self.worker).with_name("hug" + SUFFIX)
        self.assertFalse(self.hug.parent.samefile(HUG.parent))
        self.assertEqual(self.hug.read_bytes(), HUG.read_bytes())
        subprocess.run(
            [
                self.worker,
                "-IBc",
                "from importlib.util import find_spec; assert not find_spec('hug_studio')",
            ],
            check=True,
        )
        driver = self.enterContext(sync_playwright())
        self.browser = self.enterContext(
            getattr(driver, os.getenv("GUIBUILDER_BROWSER", "chromium")).launch()
        )

    def check(self, source):
        self.assertEqual(self.source.read_bytes(), source + MARKER)
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(self.db.read_bytes(), self.ledger)

    def editor(self):
        return server(
            self.root,
            HUG,
            "design",
            self.source.name,
            "--no-open",
            python=sys.executable,
        )

    def open(self, url, name):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == name]
        page = api(url, "open", target=target)
        self.assertNotIn("72418", page["html"])
        self.assertNotIn(TOOL, page["html"])
        self.assertNotIn("<form", page["html"])
        return page, {"target": target, "revision": page["revision"]}

    def design(self):
        self.source.write_bytes(PRIVATE + MARKER)
        with self.editor() as url:
            page, selected = self.open(url, "returns")
            self.assertEqual(page["html"].count("Read-only section"), 2)
            api(url, "manage", status=409, mode="review", operation=INSERT, **selected)
            self.check(PRIVATE)
        self.source.write_bytes(READY + MARKER)
        with self.editor() as url:
            checkout = None
            for name, operation, before, after in (
                ("checkout", INSERT, READY, FIRST),
                ("returns", INSERT, FIRST, BOTH),
                ("returns", NOTICE, BOTH, NOTED),
                ("returns", RETITLE, NOTED, FINAL),
            ):
                _, selected = self.open(url, name)
                proposal = selected | {"operation": operation}
                review = api(url, "manage", mode="review", **proposal)
                self.assertEqual(
                    test_manage_runtime.ManageRuntime.replay(
                        self, before + MARKER, review["diff"]
                    ),
                    after + MARKER,
                )
                if operation != NOTICE:
                    effects = " ".join(review["review"])
                    for fact in ("outstanding", "pending", '["tool"]', "no account"):
                        self.assertIn(fact, effects)
                self.assertEqual(review["html"].count("No live rows."), 2)
                if operation == NOTICE:
                    self.assertIn(ADVICE.decode(), review["html"])
                    self.assertIn(TITLE, review["html"])
                self.check(before)
                save = dict(
                    proposal, mode="save", acknowledged=True, digest=review["digest"]
                )
                if operation == RETITLE:
                    # A changed reader invalidates even a title-only review.
                    hand = before.replace(b'== "On loan"', b'== "Available"')
                    self.source.write_bytes(hand + MARKER)
                    api(url, "manage", status=409, **save)
                    self.check(hand)
                    self.source.write_bytes(before + MARKER)
                    _, selected = self.open(url, name)
                    review = api(
                        url, "manage", mode="review", operation=operation, **selected
                    )
                    save.update(selected, digest=review["digest"])
                api(url, "manage", **save)
                self.check(after)
                opened, _ = self.open(url, name)
                self.assertEqual(opened["html"], review["html"])
                if name == "checkout":
                    checkout = opened["html"]
                else:
                    untouched, _ = self.open(url, "checkout")
                    self.assertEqual(untouched["html"], checkout)
            for name, form_path, table_path, binding in (
                ("checkout", [2, 0, 0, 0], [2, 1], "loan"),
                ("returns", [2, 0, 0], [3], "handoff"),
            ):
                page, _ = self.open(url, name)

                def node(path, page=page):
                    item = page["page"]["root"]
                    for i in path:
                        item = item["children"][i]
                    return item

                self.assertEqual(node(form_path)["binding"], binding)
                table = node(table_path)["properties"]
                self.assertEqual(table["refresh_on"]["value"], binding + ".success")
                self.assertEqual(table["refresh_every"]["value"], "30")
                self.assertEqual(node([4])["kind"], "table_section")
        self.check(FINAL)
        self.source.write_bytes(FINAL)
        subprocess.run(
            [self.hug, "check", "--strict", self.source.name],
            cwd=self.root,
            check=True,
            timeout=10,
        )

    def live(self):
        return server(self.root, self.hug, "dev", self.source.name, python=self.worker)

    def desk(self, url, path="/", width=1200):
        page = self.enterContext(
            self.browser.new_page(viewport={"width": width, "height": 840})
        )
        page.set_default_timeout(5000)
        self.assertEqual(page.goto("http://" + url.netloc + path).status, 200)
        self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
        return page

    def ledger_rows(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(
                "SELECT slip,tool,returned FROM loans ORDER BY slip"
            ).fetchall()

    def shelf(self, page, status):
        row = (
            page.locator('[data-hug-table="shelf"]')
            .get_by_role("row")
            .filter(has_text=TOOL)
        )
        expect(row.get_by_role("cell")).to_have_text([TOOL, status])
        for table in page.get_by_role("table").all():
            expect(table).not_to_contain_text("7241")

    def fill(self, page, slip):
        page.get_by_role("combobox", name="Tool").select_option(TOOL)
        page.get_by_role("textbox", name="Slip", exact=True).fill(str(slip))

    def submit(self, page, button, status=303):
        with page.expect_response(lambda r: r.request.method == "POST") as response:
            page.get_by_role("button", name=button, exact=True).press("Enter")
        self.assertEqual(response.value.status, status)
        field = page.get_by_role("textbox", name="Slip", exact=True)
        if status == 303:
            expect(field).to_have_value("")
            expect(field).to_be_focused()
        elif status == 500:
            error = page.get_by_role("region", name="Check your submission")
            expect(error).to_contain_text("Check the outcome")
            expect(error).to_be_focused()
            expect(field).to_have_value("72419")
            self.shelf(page, "On loan")
        else:
            expect(
                page.get_by_role("status").filter(has_text="Check the outcome")
            ).to_be_focused()
            expect(page.get_by_role("table")).to_have_count(0)
            expect(page.get_by_role("link", name="Refresh")).to_have_count(0)

    def race(self, host):
        # Two independent fresh forms. The workers start together, but the OS
        # and server choose the actual order in which SQLite sees the writes.
        barrier = Barrier(2, timeout=5)

        def attempt(_):
            request = runtime["request"]
            status, cookie, body = request(host, path="/returns")
            self.assertEqual(status, 200)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', body)[1]
            form = {
                "_hug_form": "receive",
                "_hug_csrf": token,
                "tool": TOOL,
                "slip": "72419",
            }
            barrier.wait()
            status, _, _ = request(
                host, form, path="/returns", Cookie=cookie.split(";", 1)[0]
            )
            return status

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attempt, range(2)), [303, 403])

    def test_nested_desks_and_stale_returns(self):
        self.source.write_bytes(ORIGINAL)
        with self.live() as url:
            desk = self.desk(url)
            self.fill(desk, 72418)
            self.submit(desk, "Lend tool")
            self.shelf(desk, "On loan")
        self.assertEqual(self.ledger_rows(), [(72418, TOOL, 0)])
        self.ledger = self.db.read_bytes()
        self.design()
        with self.live() as url:
            desk = self.desk(url)
            returns = self.desk(url, "/returns", 320)
            stale = self.desk(url, "/returns")
            expect(desk.get_by_text(TITLE, exact=True)).to_be_visible()
            expect(returns.get_by_text(RETURN_TITLE, exact=True)).to_be_visible()
            expect(returns.get_by_text(ADVICE.decode(), exact=True)).to_be_visible()
            for page in (returns, stale):
                self.shelf(page, "On loan")
                self.fill(page, 72418)
            pending = returns.locator('[data-hug-table="pending"]')
            self.submit(returns, "Record return")
            self.shelf(returns, "Available")
            # Only the original shelf is connected to handoff.success.
            expect(pending.get_by_role("cell")).to_have_text(TOOL)
            pending.get_by_role("link", name="Refresh").press("Enter")
            expect(pending).to_contain_text("No entries yet.")
            desk.locator('[data-hug-table="shelf"]').get_by_role(
                "link", name="Refresh"
            ).press("Enter")
            self.shelf(desk, "Available")
            self.fill(desk, 72419)
            self.submit(desk, "Lend tool")
            self.shelf(desk, "On loan")
            # Observe a real poll at the returns desk, with a slip still in progress.
            returns.bring_to_front()
            draft = returns.get_by_role("textbox", name="Slip", exact=True)
            draft.fill("83001")
            with returns.expect_response(
                lambda r: r.request.headers.get("x-hug-table") == "shelf",
                timeout=45000,
            ) as poll:
                expect(
                    returns.locator('[data-hug-table="shelf"]')
                    .get_by_role("row")
                    .filter(has_text=TOOL)
                ).to_contain_text("On loan", timeout=45000)
            self.assertEqual(poll.value.status, 200)
            expect(draft).to_be_focused()
            expect(draft).to_have_value("83001")
            expect(pending).to_contain_text("No entries yet.")
            pending.get_by_role("link", name="Refresh").press("Enter")
            expect(pending.get_by_role("cell")).to_have_text(TOOL)
            self.submit(stale, "Record return", 403)
            expect(stale.get_by_role("textbox", name="Slip", exact=True)).to_have_value(
                "72418"
            )
            self.assertEqual(self.ledger_rows(), [(72418, TOOL, 1), (72419, TOOL, 0)])
        with self.live() as url:
            fresh = self.desk(url, "/returns")
            self.shelf(fresh, "On loan")
            self.fill(fresh, 72419)
            with closing(sqlite3.connect(self.db)) as db:
                db.execute(
                    "CREATE TRIGGER closed BEFORE UPDATE ON loans BEGIN SELECT RAISE(ABORT, 'desk closed'); END"
                )
                self.submit(fresh, "Record return", 500)
                db.execute("DROP TRIGGER closed")
            self.assertEqual(self.ledger_rows(), [(72418, TOOL, 1), (72419, TOOL, 0)])
            self.race(url.netloc)
        self.assertEqual(self.ledger_rows(), [(72418, TOOL, 1), (72419, TOOL, 1)])
        self.assertEqual(self.source.read_bytes(), FINAL)


if __name__ == "__main__":
    unittest.main()
