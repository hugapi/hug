"""Exercise the installed editor and the trusted lending app in disposable copies."""

import re
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

APP = Path(__file__).with_name("library.py").resolve()
DESIGNER = APP.parents[2]
editor = runpy.run_path(str(DESIGNER / "tests/test_runtime.py"))
runtime = runpy.run_path(str(DESIGNER.parent / "tests/test_runtime.py"))
api = editor["api"]
HUG = editor["HUG"]


class LendingDesk(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Tool library ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "loans.sqlite3"
        self.script = self.root / APP.name
        self.original = APP.read_bytes()
        self.script.write_bytes(self.original)

    def web(self):
        return runtime["server"](self.root, APP.name, dev=True)

    def designer(self):
        return editor["server"](
            self.root, HUG, "design", APP.name, "--no-open", python=sys.executable
        )

    def desk(self, host, path="/"):
        """Keep each session's own page and token so stale submissions are real."""
        status, cookie, html = runtime["request"](host, path=path)
        self.assertEqual(status, 200)
        cookie = cookie.split(";", 1)[0]
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        key = "lend" if path == "/" else "receive"
        self.assertIn(f'data-refresh-on="{key}"', html)
        self.assertRegex(html, r'<select [^>]*name="tool"')
        self.assertIn('value="Fruit picker"', html)

        def submit(slip, *, tool="Fruit picker", expected=303):
            values = {"_hug_form": key, "_hug_csrf": token, "tool": tool, "slip": slip}
            code, _, body = runtime["request"](host, values, path=path, Cookie=cookie)
            self.assertEqual(code, expected)
            return body.replace(token, "[session]")

        return html.replace(token, "[session]"), submit

    def open_loans(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(
                "SELECT tool, slip FROM loans WHERE returned = 0 ORDER BY tool"
            ).fetchall()

    def test_two_desks_restart_and_stale_returns(self):
        with self.web() as host:
            page, lend = self.desk(host)
            self.assertEqual(page.count("Available"), 3)
            _, other = self.desk(host)
            lend(72418)
            other(72419, expected=403)
            self.assertEqual(self.open_loans(), [("Fruit picker", 72418)])
        with self.web() as host:
            page, receive = self.desk(host, "/returns")
            self.assertIn("Slip in hand", page)
            self.assertIn("Missing slip", page)
            self.assertEqual(page.count("On loan"), 1)
            self.assertNotIn("72418", page)
            receive(72419, expected=403)
            receive(72418, tool="Bike pump", expected=403)
            self.assertEqual(self.open_loans(), [("Fruit picker", 72418)])
            receive(72418)
            self.assertEqual(self.open_loans(), [])
            _, lend = self.desk(host)
            lend(72418, tool="Tile cutter", expected=403)
            lend(72419)
            receive(72418, expected=403)
            self.assertEqual(self.open_loans(), [("Fruit picker", 72419)])

    def test_validation_and_failed_write(self):
        with self.web() as host, closing(sqlite3.connect(self.db)) as db:
            _, lend = self.desk(host)
            self.assertIn('aria-invalid="true"', lend("bad", expected=400))
            lend(72418, tool="Unknown", expected=400)
            lend(0, expected=403)
            db.execute("""
                CREATE TRIGGER paused BEFORE INSERT ON loans
                BEGIN SELECT RAISE(ABORT, 'desk closed'); END
            """)
            self.assertIn("Check the outcome", lend(72418, expected=500))
            self.assertEqual(self.open_loans(), [])
            db.execute("DROP TRIGGER paused")
            lend(72418)
            self.assertEqual(self.open_loans(), [("Fruit picker", 72418)])

    def test_python_component_stays_read_only(self):
        guarded = self.original + b'\nopen("imported", "w").close()\n'
        self.script.write_bytes(guarded)
        with self.designer() as url:
            names = [t["name"] for t in api(url, "project")["targets"]]
            self.assertNotIn("_desk_note", names)
            target = names.index("returns")
            opened = api(url, "open", target=target)
            self.assertIn("Python", opened["readonly"])
            self.assertEqual(opened["page"]["route"], "/returns")
            self.assertEqual(opened["html"].count("Read-only section"), 2)
            self.assertNotIn("Missing slip", opened["html"])
            self.assertIn("Record return", opened["html"])
            base = {"target": target, "revision": opened["revision"]}
            edits = [{"op": "text", "path": [0], "value": "Changed"}]
            for mode in ("preview", "review", "save"):
                api(url, "layout", **base, edits=edits, mode=mode, status=409)
            api(url, "review", **base, overrides={"button": "Changed"}, status=409)
        self.assertEqual(list(self.root.iterdir()), [self.script])
        self.assertEqual(self.script.read_bytes(), guarded)

    def test_page_edit_survives_runtime(self):
        subprocess.run(
            [HUG, "check", "--strict", APP.name],
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=10,
        )
        edits = [
            {"op": "text", "path": [0], "value": "Saturday tool library"},
            {"op": "button", "path": [2, 0], "value": "Check out tool"},
        ]
        with self.designer() as url:
            names = [t["name"] for t in api(url, "project")["targets"]]
            target = names.index("checkout")
            opened = api(url, "open", target=target)
            self.assertIsNone(opened["readonly"])
            self.assertNotIn("<form", opened["html"])
            self.assertNotIn("Fruit picker", opened["html"])
            form, table = opened["page"]["root"]["children"][2]["children"]
            self.assertEqual(form["fields"], ["tool", "slip"])
            self.assertEqual(table["fields"], ["tool", "status"])
            self.assertEqual(table["properties"]["refresh_on"]["value"], "loan.success")
            base = {"target": target, "revision": opened["revision"]}
            draft = api(url, "layout", **base, mode="preview", edits=edits)
            self.assertIn("Saturday tool library", draft["html"])
            review = api(url, "layout", **base, mode="review", edits=edits)
            self.assertIn('button="Check out tool"', review["diff"])
            self.assertNotIn("INSERT", review["diff"])
            save = dict(base, mode="save", digest=review["digest"])
            api(url, "layout", **save, edits=edits[:1], status=409)
            self.assertEqual(self.script.read_bytes(), self.original)
            api(url, "layout", **save, edits=edits)
            self.assertEqual(api(url, "open", target=target)["html"], draft["html"])
        self.assertEqual(list(self.root.iterdir()), [self.script])
        expected = self.original.replace(b"Maple Street", b"Saturday").replace(
            b"Lend tool", b"Check out tool"
        )
        self.assertEqual(self.script.read_bytes(), expected)
        with self.web() as host:
            page, lend = self.desk(host)
            self.assertIn("<h1>Saturday tool library</h1>", page)
            self.assertIn(">Check out tool</button>", page)
            lend(72418)
            self.assertEqual(self.open_loans(), [("Fruit picker", 72418)])
            self.assertIn("On loan", self.desk(host, "/returns")[0])


if __name__ == "__main__":
    unittest.main()
