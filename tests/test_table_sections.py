"""Exercise the shared table examples through an installed development server."""

import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import request, server

GUIDE = Path(__file__).resolve().parents[1] / "research/table-sections-runtime.md"
APP = GUIDE.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
ADA = {"Authorization": "Demo Ada"}
LIN = {"Authorization": "Demo Lin"}
WORK = {"X-Hug-Table": "work"}


class TableSections(unittest.TestCase):
    def start(self, source=APP):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "app.py"
        self.path.write_text(source, encoding="utf-8")
        self.log = self.root / "stderr"
        self.host = self.enterContext(
            server(self.root, "app.py", dev=True, stderr_path=self.log)
        )

    def get(self, path, status=200, **headers):
        actual, _, body = request(self.host, path=path, **headers)
        self.assertEqual(actual, status, body[:120])
        for hidden in (
            "internal cost",
            "internal notes",
            "_owner",
            "Demo Ada",
            "Demo Lin",
        ):
            self.assertNotIn(hidden, body)
        return body

    def test_library_filter_and_cursor_belong_to_the_current_url(self):
        self.start()
        query = "?filter.stock.category=tools&cursor.stock=1"
        for route in ("/library", "/returns"):
            body = self.get(route + query)
            self.assertIn("Available now", body)
            self.assertIn("<td>Hammer</td>", body)
            self.assertNotIn("Guidebook", body)
            self.assertIn(route + "?", body)
            fragment = self.get(route, **{"X-Hug-Table": "stock"})
            self.assertIn("<td>Guidebook</td>", fragment)
            self.assertNotIn("Hammer", fragment)
            self.assertNotIn("Available now", fragment)
            self.get(route, 404, **WORK)

    def test_guarded_titles_do_not_supply_identity_or_disclose_hidden_fields(self):
        self.start()
        for route, title in (("/queue", "Your tasks"), ("/desk", "Repairs")):
            self.get(route, 403)
            self.get(route, 403, **WORK)
            body = self.get(route, **ADA)
            self.assertIn(title, body)
            self.assertIn("<td>Drill open</td>", body)
            self.assertNotIn("Hammer open", body)
            fragment = self.get(
                route + "?filter.work.status=done&cursor.work=1", **LIN, **WORK
            )
            self.assertIn("<td>Saw done</td>", fragment)
            self.assertNotIn("Pump done", fragment)
            self.get(route + "?filter.work.status=unknown", 400, **ADA)
            self.get(route + "?filter.work._actor=Lin", 400, **ADA, **WORK)

    def test_rejection_precedes_reader_execution(self):
        # Instrument the example only for proving that rejected requests do no reads.
        source = APP.replace("    jobs =", '    Path("called").touch()\n    jobs =')
        self.start(
            source
            + """
@hug.page("/unguarded")
def unguarded():
    return assigned(title="No provider")

@hug.page("/duplicate", provide={"_actor": identify})
def duplicate(*, _actor):
    return hug.column(assigned(title="First"), assigned(title="Second"))

@hug.page("/clash", provide={"_actor": identify})
def clash(*, _actor):
    return hug.column(assigned(title="First"), hug.table(inventory, key="work"))
"""
        )
        called = self.root / "called"
        self.get("/queue", **ADA)
        self.assertTrue(called.exists())
        called.unlink()
        self.get("/unguarded", 403, **ADA)
        for route in ("/duplicate", "/clash"):
            self.get(route, 500, **ADA)
            self.get(route, 500, **LIN, **WORK)
        self.assertIn("Duplicate component key", self.log.read_text())
        (self.root / "revoked").touch()
        for route in ("/desk", "/queue"):
            self.get(route, 403, **LIN, **WORK)
            self.get(route, 403, **ADA)
        self.assertFalse(called.exists())

    def test_private_column_is_rejected_before_read(self):
        self.start(
            APP.replace('columns=["task"]', 'columns=["_owner"]').replace(
                "    jobs =", '    Path("called").touch()\n    jobs ='
            )
        )
        self.get("/queue", 500, **LIN)
        self.assertFalse((self.root / "called").exists())

    def test_edit_one_guarded_title_preserves_filter_and_authority(self):
        self.start()
        path = "/queue?filter.work.status=done&cursor.work=1"
        self.assertIn("Your tasks", self.get(path, **ADA))
        self.path.write_text(
            APP.replace('title="Your tasks"', 'title="For review"'), encoding="utf-8"
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                status, _, page = request(self.host, path=path, **ADA)
            except ConnectionError:
                # The development worker can release the socket during reload.
                pass
            else:
                if status == 200 and "For review" in page:
                    break
            time.sleep(0.05)
        else:
            self.fail(self.log.read_text())
        self.assertIn("<td>Pump done</td>", page)
        self.assertIn("Repairs", self.get("/desk", **LIN))
        self.get(path, 403)
