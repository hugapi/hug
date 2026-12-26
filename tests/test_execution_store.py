"""Exercise workshop writes on two isolated workers using one server database."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from test_runtime import HUG, server_process

JOURNAL = Path(__file__).resolve().parents[1] / "examples/workshop/journal/file.py"
NOTE = "Only-in-the-workshop-Birch"


@unittest.skipUnless(os.name == "posix", "Unix socket trial")
class ExecutionStore(unittest.TestCase):
    def setUp(self):
        # Keep socket names within AF_UNIX limits even in long build trees.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/tmp")))
        self.host = self.root / "server"
        self.host.mkdir()
        self.client = self.root / "client"
        self.client.mkdir()
        self.db = self.host / "workshop.sqlite3"
        # Serve the existing functions without the local page registration.
        source, page, _ = JOURNAL.read_text().partition("@hug.page")
        self.assertTrue(page)
        self.script = self.host / "file.py"
        self.script.write_text(source)

    def check_private(self, output):
        for marker in (NOTE, str(self.host), self.db.name, "entries.add", "Traceback"):
            self.assertNotIn(marker, output)

    @contextmanager
    def serve(self, operation, suffix=""):
        endpoint = self.root / (operation + suffix)
        out, err = endpoint.with_suffix(".out"), endpoint.with_suffix(".err")
        with server_process(
            [HUG, "serve", operation, "--socket", endpoint],
            cwd=self.host,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            output=out,
            errors=err,
        ) as process:
            deadline = time.monotonic() + 10
            while b"\n" not in out.read_bytes():
                if process.poll() is not None or time.monotonic() > deadline:
                    self.fail(err.read_text())
                time.sleep(0.01)
            self.assertTrue(endpoint.is_socket())
            yield endpoint
        self.check_private(out.read_text() + err.read_text())

    def command(self, endpoint, operation, *args, action="run", status=0):
        result = subprocess.run(
            [HUG, action, operation, *args, "--remote-only", "--on", endpoint],
            cwd=self.client,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.check_private(result.stdout + result.stderr)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(list(self.client.iterdir()), [])
        return result.stderr if status else result.stdout.strip()

    def rows(self):
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as db:
            return [
                (entry, revision, json.loads(payload))
                for entry, revision, payload in db.execute(
                    "SELECT id, revision, payload FROM hug_records ORDER BY id"
                )
            ]

    def test_two_workers_correct_one_entry_and_recover_after_restart(self):
        with self.serve("record") as writer, self.serve("correct") as editor:
            self.command(writer, "record", action="inspect")
            self.command(editor, "correct", action="inspect")
            self.command(writer, "record", "Sand", "--quantity", "0", status=2)
            self.assertFalse(self.db.exists())
            result = self.command(
                writer, "record", "Sand", "--note", NOTE, "--minutes-ago", "30"
            )
            self.assertEqual(result, "Saved entry 1.")
            self.assertEqual(self.command(writer, "record", "Cut"), "Saved entry 2.")
            (entry, revision, row), other = self.rows()
            self.assertEqual(
                (entry, revision, row["note"], row["quantity"]), (1, 1, NOTE, 1)
            )
            self.assertEqual(
                datetime.fromisoformat(row["recorded"])
                - datetime.fromisoformat(row["occurred"]),
                timedelta(minutes=30),
            )
            self.assertEqual(
                self.command(editor, "correct", "1", "1", "4"), "Corrected entry 1."
            )
            expected = [(1, 2, row | {"quantity": 4}), other]
            self.assertEqual(self.rows(), expected)
            stale = self.command(editor, "correct", "1", "1", "5", status=2)
            self.assertIn("Refresh Recent", stale)
            self.assertEqual(self.rows(), expected)
            self.command(writer, "correct", "1", "2", "5", status=2)
            self.assertEqual(self.rows(), expected)
        with self.serve("correct", "-restarted") as editor:
            self.assertEqual(
                self.command(editor, "correct", "1", "2", "5"), "Corrected entry 1."
            )
        self.assertEqual(self.rows(), [(1, 3, row | {"quantity": 5}), other])

    def test_lost_reply_does_not_replay_insert_on_reconnect(self):
        with self.serve("record") as writer:
            description = json.loads(self.command(writer, "record", action="inspect"))
            event = {
                "action": "invoke",
                "name": "record",
                "id": description["id"],
                "values": {"task": "Paint", "note": NOTE},
            }
            # Disconnect before receiving a receipt. Reopen with a read only.
            with socket.socket(socket.AF_UNIX) as conn:
                conn.settimeout(5)
                conn.connect(str(writer))
                conn.sendall(json.dumps(event).encode())
                conn.shutdown(socket.SHUT_WR)
            self.command(writer, "record", action="inspect")
            (entry,) = self.rows()
            self.assertEqual((entry[0], entry[1], entry[2]["note"]), (1, 1, NOTE))

    def test_registered_page_cannot_be_rebound_as_an_unguarded_action(self):
        self.script.write_text(JOURNAL.read_text())
        with self.serve("record") as writer:
            self.command(writer, "record", "Sand", "--note", NOTE, status=2)
        self.assertFalse(self.db.exists())
