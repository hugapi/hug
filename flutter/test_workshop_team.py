"""Run from the checkout with the installed core and a disposable SQLite file."""

import os
import runpy
import secrets
import tempfile
import unittest
from contextlib import chdir
from datetime import UTC, timedelta
from pathlib import Path
from unittest.mock import patch

import hug
from hug import _worker

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples/workshop_team/app.py"
RUNTIME = runpy.run_path(str(HERE / "runtime.py"))


class Workshop(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(
            patch.dict(
                os.environ,
                WORKSHOP_KIM=secrets.token_hex(32),
                WORKSHOP_JO=secrets.token_hex(32),
            )
        )
        self.source = Path("app.py").resolve()
        self.source.write_bytes(EXAMPLE.read_bytes())
        self.open()

    def open(self):
        self.app = _worker._load(self.source)
        template = RUNTIME["Session"]()
        RUNTIME["prepare"](
            template,
            self.app,
            self.source,
            None,
            lambda value: value,
            None,
            {"sign_in": True},
        )
        self.clients = RUNTIME["_WebAccounts"](template)
        self.addCleanup(self.clients.close)
        self.kim = self.login(os.environ["WORKSHOP_KIM"])["access"]
        self.jo = self.login(os.environ["WORKSHOP_JO"])["access"]

    def login(self, key):
        return self.clients.respond({"action": "sign_in", "authorization": key})

    def submit(self, client, form, **values):
        return self.clients.respond(
            {"action": "submit", "id": form, "access": client, "values": values}
        )

    def read(self, client, **filters):
        return self.clients.respond(
            {"action": "read", "id": "recent", "access": client, "filters": filters}
        )

    def lookup(self, client):
        return self.clients.respond(
            {
                "action": "lookup",
                "id": "start",
                "access": client,
                "field": "project",
                "query": "bin",
            }
        )

    def start(self):
        self.assertIn(
            "result", self.submit(self.kim, "create_project", title="Cabinet")
        )
        (item,) = self.lookup(self.jo)["items"]
        self.assertEqual(item, {"id": "1", "label": "Cabinet"})
        self.assertIn(
            "result", self.submit(self.jo, "start", project=item["id"], task="Cut")
        )

    def test_shared_correction_and_rule_change_after_restart(self):
        self.start()
        (row,) = self.read(self.jo)["rows"]
        self.assertEqual(row[:5], ["2", "1", "Cabinet", "Cut", "Running"])
        self.assertEqual(row[7:], ["Jo", "Jo", ""])
        self.assertEqual(self.read(self.kim, show="Started by me")["rows"], [])
        self.assertEqual(self.read(self.jo, show="Started by me")["rows"], [row])
        self.assertEqual(self.read(self.kim)["rows"], [row])
        revision = {"entry": row[0], "revision": row[1], "status": "Done"}
        for status, note, field in [
            ("Done", " ", "note"),
            ("Paused", "valid", "status"),
        ]:
            with self.subTest(status=status):
                result = self.submit(
                    self.kim, "revise", **(revision | {"status": status}), note=note
                )
                self.assertIn(field, result["errors"])
                self.assertEqual(self.read(self.kim)["rows"], [row])
        self.assertIn(
            "result", self.submit(self.kim, "revise", **revision, note="Ready to sand")
        )
        stale = self.submit(self.jo, "revise", **revision, note="Different")
        self.assertIn("revision", stale["errors"])
        (done,) = self.read(self.jo)["rows"]
        self.assertEqual(done[:5], ["2", "2", "Cabinet", "Cut", "Done"])
        self.assertEqual(done[7:], ["Jo", "Kim", "Ready to sand"])
        saved = self.app.sessions.get(2).record
        self.assertEqual(saved.started.utcoffset(), UTC.utcoffset(None))
        self.assertGreaterEqual(saved.completed, saved.started)
        reopen = self.submit(
            self.jo, "revise", entry="2", revision="2", status="Running", note="More"
        )
        self.assertIn("status", reopen["errors"])
        self.assertEqual(self.read(self.jo)["rows"], [done])
        self.clients.close()
        updated = EXAMPLE.read_text().replace('"Paint"]', '"Paint", "Polish"]')
        self.source.write_text(updated)
        self.open()
        self.assertEqual(self.read(self.jo)["rows"], [done])
        self.assertIn(
            "result", self.submit(self.kim, "start", project="1", task="Polish")
        )
        latest, earlier = self.read(self.kim)["rows"]
        self.assertEqual(latest[3], "Polish")
        self.assertEqual(earlier, done)

    def test_lookup_and_mutation_require_current_membership(self):
        self.assertTrue(self.login("invalid")["denied"])
        self.assertTrue(self.lookup(None)["denied"])
        self.assertIn(
            "project", self.submit(self.kim, "start", project="8", task="Cut")["errors"]
        )
        self.assertEqual(self.read(self.kim)["rows"], [])
        self.start()
        first = self.app.sessions.get(2).record.started
        with self.assertRaises(hug.InputError):
            self.app.sessions.update(2, 1, completed=first - timedelta(seconds=1))
        self.assertEqual(self.app.sessions.get(2).revision, 1)
        os.environ["WORKSHOP_KIM"] = secrets.token_hex(32)
        self.assertTrue(self.lookup(self.kim)["denied"])
        self.assertTrue(
            self.submit(self.kim, "start", project="1", task="Sand")["denied"]
        )
        self.assertEqual(len(self.read(self.jo)["rows"]), 1)

    def test_unrecognized_stored_choice_never_prefills_a_different_status(self):
        self.start()
        self.clients.close()
        stale = EXAMPLE.read_text().replace('else "Running"', 'else "Unknown"')
        self.source.write_text(stale)
        self.open()
        result = self.read(self.jo)
        self.assertIn("error", result)
        self.assertNotIn("rows", result)
        self.assertEqual(self.app.sessions.get(2).revision, 1)


if __name__ == "__main__":
    unittest.main()
