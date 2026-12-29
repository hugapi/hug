"""An application must explicitly drain and reconcile its local outbox."""

import json
from contextvars import ContextVar

_pending = ContextVar("outbox", default=None)


def defer(key: str, payload):
    """Stage one JSON message for the successful commit of this attempt."""
    pending = _pending.get()
    if pending is None:
        raise RuntimeError("Use defer only in a managed task")
    if not isinstance(key, str) or not key or key in pending:
        raise ValueError("Choose a distinct, stable delivery key")
    pending[key] = json.dumps(payload, allow_nan=False, sort_keys=True)


class Outbox:
    def __init__(self, queue):
        self.queue = queue
        with queue.transaction() as db:
            db.execute("""create table if not exists outbox(
                key text primary key, job text not null, payload text not null,
                state text not null, receipt text)""")

    def commit(self, db, job, pending):
        for key, payload in pending.items():
            db.execute(
                "insert into outbox values(?,?,?,'pending',null)", (key, job, payload)
            )

    def list(self):
        with self.queue.transaction(read=True) as db:
            return [
                dict(row)
                for row in db.execute("select key,job,state from outbox order by rowid")
            ]

    def deliver(self, key, handler):
        """Mark uncertain before leaving SQLite. Never resend a claimed message."""
        with self.queue.transaction() as db:
            row = db.execute(
                "select payload from outbox where key=? and state='pending'", (key,)
            ).fetchone()
            if not row:
                raise ValueError("No pending delivery for this key")
            db.execute("update outbox set state='uncertain' where key=?", (key,))
        receipt = handler(key, json.loads(row["payload"]))
        self.confirm(key, receipt)

    def confirm(self, key, receipt):
        """Record a verified external receipt without calling the handler."""
        if not isinstance(receipt, str) or not receipt:
            raise ValueError("Verify a nonempty delivery receipt")
        with self.queue.transaction() as db:
            if not db.execute(
                "update outbox set state='delivered', receipt=? where key=? and state='uncertain'",
                (receipt, key),
            ).rowcount:
                raise ValueError("No outstanding receipt")
