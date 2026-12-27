"""HOPE 332 sequence. A failing read or receipt cannot replay a committed write."""

import runpy
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from hug import _worker

RUNTIME = runpy.run_path(str(Path(__file__).with_name("runtime.py")))
APP = """from dataclasses import dataclass
from datetime import UTC, datetime
import hug

@dataclass
class Entry:
    timestamp: datetime
    note: str

def transition(previous, proposed):
    if proposed.note == "refuse":
        raise hug.InputError("note", "Choose another note.")

def reopen():
    return hug.store.sqlite("events.db").collection("events", Entry, check_update=transition)

log=reopen()
calls=[]
bad_receipt=False
bad_read=False

def _receipt(result, revision):
    calls.append("check")
    return result == revision + 1

@hug.ensure(_receipt)
def correct(entry:int, revision:int, note:str) -> int:
    calls.append("write")
    try:
        changed = log.update(entry,revision,note=note)
    except hug.store.Conflict:
        raise hug.InputError("revision", "Reload first.") from None
    return 938812 if bad_receipt else changed.revision

def recent(cursor=None,limit=5):
    calls.append("read")
    if bad_read:
        raise RuntimeError("PRIVATE")
    return log.snapshots(cursor, limit).map(lambda row: {"entry":row.id,"revision":row.revision,"note":row.record.note})

@hug.page("/")
def home():
    edit=hug.form(correct)
    return hug.column(edit, hug.table(recent, columns=["entry","revision","note"],refresh_on=edit.success))
"""


class PostconditionState(unittest.TestCase):
    def test_atomic_update_and_no_replay_after_failure(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        source = Path("app.py").resolve()
        source.write_text(APP)
        app = _worker._load(source)
        start = app.datetime(2026, 1, 1, tzinfo=app.UTC)
        key = app.log.add(app.Entry(start, "Cut"))
        other = app.log.add(app.Entry(start, "Sand"))
        untouched = app.log.get(other)

        def client():
            session = RUNTIME["Session"]()
            RUNTIME["prepare"](session, app, source, None, lambda v: v, None)
            return session.respond

        a, b = client(), client()
        read = {"action": "read", "id": "recent"}

        def update(send, rev, note):
            return send(
                {
                    "action": "submit",
                    "id": "correct",
                    "values": {"entry": str(key), "revision": str(rev), "note": note},
                }
            )

        def verify(note, revision):
            db = app.reopen()
            self.assertEqual(db.count(), 2)
            row = db.get(key)
            self.assertEqual(
                (row.id, row.revision, row.record.timestamp, row.record.note),
                (key, revision, start, note),
            )
            self.assertEqual(db.get(other), untouched)

        self.assertEqual(app.calls, [])
        stale = b(read)["rows"][-1][1]
        self.assertEqual(stale, "1")
        self.assertEqual(update(a, 1, "Saw")["result"], "2")
        verify("Saw", 2)
        self.assertIn("revision", update(b, stale, "Old")["errors"])
        self.assertIn("note", update(a, 2, "refuse")["errors"])
        verify("Saw", 2)
        self.assertEqual(app.calls, ["read", "write", "check", "write", "write"])
        app.calls.clear()
        app.bad_read = True
        self.assertEqual(update(a, 2, "Fit")["result"], "3")
        failure = a(read)
        self.assertIn("error", failure)
        self.assertNotIn("PRIVATE", str(failure))
        verify("Fit", 3)
        app.bad_read = False
        self.assertEqual(a(read)["rows"][-1][-1], "Fit")
        self.assertEqual(app.calls, ["write", "check", "read", "read"])
        app.calls.clear()
        app.bad_receipt = True
        self.assertEqual(update(b, 3, "Polish"), {"error": RUNTIME["UNKNOWN"]})
        verify("Polish", 4)
        self.assertEqual(app.calls, ["write", "check"])


class ListGuarantee(unittest.TestCase):
    def test_receipt_requires_reviewed_read_and_runs_once(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        source = Path("app.py").resolve()
        source.write_text("""from dataclasses import dataclass
import hug

@dataclass
class Record:
    label: str

_records = [Record("withheld-value")]
checks = []
accept = False

def add(record: Record):
    _records.append(record)

def _public(result):
    checks.append(len(result))
    return accept

@hug.ensure(_public)
def recent() -> list[Record]:
    return _records
""")
        app = _worker._load(source)

        def client():
            session = RUNTIME["Session"]()
            RUNTIME["prepare"](
                session, app, source, ["add", "recent"], lambda v: v, None
            )
            return session

        plain = client()
        self.assertNotIn("recent", plain.tables)
        self.assertEqual(app.checks, [])
        submit = {"action": "submit", "id": "recent", "values": {}}
        self.assertEqual(plain.respond(submit), {"error": RUNTIME["UNKNOWN"]})
        self.assertEqual(app.checks, [1])

        app.hug.refresh(app.recent, after=app.add)
        linked = client()
        self.assertEqual(app.checks, [1])
        read = {"action": "read", "id": "recent"}
        reply = linked.respond(read)
        self.assertIn("error", reply)
        self.assertNotIn("withheld-value", str(reply))
        app.accept = True
        self.assertEqual(linked.respond(read)["rows"], [["withheld-value"]])
        self.assertEqual(app.checks, [1, 1, 1])
