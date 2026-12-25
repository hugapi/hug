"""Crash-recovery evidence must distinguish missing writes and private log data."""

import json
import os
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools/check_interruption.py"
TRIAL = runpy.run_path(str(SCRIPT))


class Interruption(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_reconcile_commit_identity_and_detect_duplicates(self):
        db = self.root / "board.sqlite3"
        acknowledged, uncertain = TRIAL["FIRST"], TRIAL["AFTER"]
        check = TRIAL["check_rows"]

        def insert(connection, item):
            payload = json.dumps({"_email": item[0], "text": item[1]})
            connection.execute(
                "INSERT INTO hug_records(collection,payload) VALUES ('posts', ?)",
                (payload,),
            )

        with closing(sqlite3.connect(db)) as connection:
            with connection:
                connection.execute(
                    "CREATE TABLE hug_records(id INTEGER PRIMARY KEY,collection TEXT,payload TEXT)"
                )
                insert(connection, acknowledged)
            check(db, [acknowledged])
            with self.assertRaises(AssertionError):
                check(db, [acknowledged, uncertain])
            with connection:
                insert(connection, uncertain)
            check(db, [acknowledged, uncertain])
            with self.assertRaises(AssertionError):
                check(db, [acknowledged, (acknowledged[0], uncertain[1])])
            with connection:
                insert(connection, uncertain)
            with self.assertRaises(AssertionError):
                check(db, [acknowledged, uncertain])

    def test_keep_both_errors_without_request_headers_or_private_fields(self):
        (self.root / "Caddyfile").write_text("@trial header X-Hug-Trial testCanary")
        proxy = self.root / "proxy.log"
        worker = self.root / "worker.log"
        entries = (
            json.dumps({"status": 502, "request": {"method": "POST"}}) + "\n"
        ) * 2
        sessions = [("name=unsharedCookie", "privateFormToken")]
        check = TRIAL["check_logs"]
        proxy.write_text(entries)
        check(self.root, sessions)
        for text in (
            "",
            entries.splitlines()[0],
            entries.replace('"method"', '"headers": {}, "method"'),
        ):
            proxy.write_text(text)
            with self.assertRaises(AssertionError):
                check(self.root, sessions)
        proxy.write_text(entries)
        for secret in [
            "testCanary",
            "unsharedCookie",
            "privateFormToken",
            *TRIAL["EMAILS"],
            "Traceback",
        ]:
            for log in (proxy, worker):
                log.write_text(secret + "\n" + entries)
                with self.assertRaisesRegex(AssertionError, "Private data") as error:
                    check(self.root, sessions)
                self.assertNotIn(secret, str(error.exception))
                log.write_text(entries)

    @unittest.skipUnless(
        os.name == "posix" and os.getenv("HUG_TEST_INTERRUPTION") == "1",
        "opt-in Caddy loopback trial",
    )
    def test_interrupt_before_and_after_real_commit(self):
        self.addCleanup(os.umask, os.umask(0o077))
        TRIAL["run"]()
