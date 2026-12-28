"""Exercise one native authoring session against the installed CLI."""

import contextlib
import json
import tempfile
import unittest
from pathlib import Path

from hug._example_flutter import Session


class AuthorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.chdir(self.root))
        self.code = Path("parcel.py")
        self.called = self.root / "called"
        self.code.write_text(f"""from pathlib import Path
def quote(weight: int):
    with Path({str(self.called)!r}).open("a") as f: f.write("x")
    return weight*2
""")
        self.companion = Path("parcel.quote.examples.json")
        self.fixture = Path("parcel.quote.hug.json")
        self.open()

    def open(self):
        self.session = Session("parcel.py:quote")
        self.addCleanup(self.session.pages.close)
        self.page = self.session.respond({"action": "open"})["example_author"]
        self.assertEqual(self.page["page"], "browse", self.page)

    def send(self, action, page, **kw):
        self.page = self.session.respond(
            {"action": action, "step": self.page["step"], **kw}
        )
        self.assertEqual(self.page["page"], page, self.page)

    def review(self, expected="6", adapters=""):
        self.send("choose", "edit", index=0)
        self.send(
            "review",
            "review",
            values={"0": "Small", "1": "3", "2": expected, "3": adapters},
        )

    def test_run_edit_and_save_independent_expectation(self):
        self.review("9")
        self.assertFalse(self.called.exists())
        self.send("run", "review", confirm="RUN")
        self.assertIn("FAIL", self.page["observed"])
        self.assertEqual(self.page["expected"], "9")
        self.assertFalse(self.page["canRun"])
        self.send("edit", "edit")
        self.assertEqual(self.page["fields"][2]["value"], "9")
        self.send(
            "review", "review", values={"0": "Small", "1": "3", "2": "6", "3": ""}
        )
        self.assertNotIn("observed", self.page)
        self.send("approve", "save", confirm="APPROVE")
        self.assertFalse(self.companion.exists())
        self.assertIn("Small", self.page["edit"])
        self.send("save", "done", confirm="SAVE")
        self.assertEqual(self.called.read_text(), "x")
        self.assertEqual(
            json.loads(self.companion.read_text())["cases"][0]["expectation"]["value"],
            6,
        )
        self.open()
        self.send("choose", "edit", index=1)
        self.assertEqual(self.page["fields"][1]["value"], "6")
        self.send("cancel", "cancelled")

    def test_interface_save_reopen_and_stale_file(self):
        self.review(adapters="ALL")
        self.send("run", "review", confirm="RUN")
        self.assertIn("PASS", self.page["observed"])
        self.send("approve", "save", confirm="APPROVE")
        self.send("save", "done", confirm="SAVE")
        original = self.fixture.read_bytes()
        self.open()
        self.send("choose", "edit", index=1)
        values = {f["key"]: f["value"] for f in self.page["fields"]}
        self.send("review", "review", values=values)
        self.send("approve", "save", confirm="APPROVE")
        self.code.write_text("raise AssertionError")
        self.send("save", "error", confirm="SAVE")
        self.assertIn("changed", self.page["message"])
        self.assertEqual(self.fixture.read_bytes(), original)

    def test_bad_json_retains_draft_and_stale_run_is_never_replayed(self):
        self.send("choose", "edit", index=0)
        data = {"0": "Tiny", "1": "3", "2": "{", "3": ""}
        self.send("review", "edit", values=data)
        self.assertTrue(self.page["error"])
        self.assertEqual([f["value"] for f in self.page["fields"]], list(data.values()))
        self.send("review", "review", values={**data, "2": "6"})
        step = self.page["step"]
        self.send("run", "review", confirm="RUN")
        reply = self.session.respond({"step": step, "action": "run", "confirm": "RUN"})
        self.assertEqual(reply["page"], "error")
        self.assertEqual(self.called.read_text(), "x")
        self.assertFalse(self.companion.exists())

    def test_save_cannot_skip_approval(self):
        self.review()
        self.send("save", "error", confirm="SAVE")
        self.assertFalse(self.called.exists())
        self.assertFalse(self.companion.exists())
