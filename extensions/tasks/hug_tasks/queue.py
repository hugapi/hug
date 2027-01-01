"""Process-safe local queue for trusted functions and JSON values."""

import asyncio
import inspect
import json
import math
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar
from uuid import uuid4
from weakref import WeakValueDictionary

from hug.running import check_cancelled, execution

from ._calls import before_effect, bind_inputs, in_context, invoke, validate_call
from .outbox import Outbox, _pending

F = TypeVar("F", bound=Callable)
_active = ContextVar("current_job", default=None)
_missing = object()


def _validate_follow(offset, interval):
    if type(offset) is not int or not 0 <= offset < 2**63:
        raise ValueError("Use a nonnegative event offset")
    if type(interval) not in (float, int) or not 0 < interval <= threading.TIMEOUT_MAX:
        raise ValueError(
            f"Use a positive poll interval up to {threading.TIMEOUT_MAX} seconds"
        )


def _pause_follow(interval):
    # A slow polling policy should not delay releasing a cancelled observer.
    end = time.monotonic() + interval
    while True:
        check_cancelled()
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.1))


@dataclass(frozen=True)
class Policy:
    name: str
    repeatable: bool
    retries: int
    timeout: float | None
    backoff: float


def _policy(fn):
    """Bind the worker to the actions declared when this node was queued."""
    bound = vars(fn.__queue_task__).copy()
    actions, seen = [], set()
    while fn is not None and fn not in seen:
        seen.add(fn)
        action = getattr(fn, "__hug_action__", None)
        if action is not None and action not in actions:
            actions.append(action)
        fn = getattr(fn, "__wrapped__", None)
    if actions:
        bound["actions"] = actions
    return bound


def task(
    *,
    name: str | None = None,
    repeatable: bool = False,
    retries: int = 0,
    timeout: float | None = None,
    backoff: float = 1,
) -> Callable[[F], F]:
    if (
        type(repeatable) != bool
        or type(retries) != int
        or not 0 <= retries <= 20
        or retries
        and not repeatable
    ):
        raise ValueError("Retries require repeatable=True and a limit of 1–20")
    if (
        not math.isfinite(backoff)
        or backoff < 0
        or timeout is not None
        and (not math.isfinite(timeout) or timeout <= 0)
    ):
        raise ValueError("Choose finite nonnegative backoff and positive timeout")

    def mark(fn: F) -> F:
        label = fn.__name__ if name is None else name
        if (
            not label.isidentifier()
            or label.startswith("_")
            or hasattr(fn, "__queue_task__")
        ):
            raise ValueError("Choose a unique public task name")
        vars(fn)["__queue_task__"] = Policy(
            label, repeatable, retries, timeout, backoff
        )
        return fn

    return mark


def workflow(**options):
    def mark(fn):
        fn.__queue_workflow__ = True
        return task(**options)(fn)

    return mark


def depends(*parents):
    def mark(fn):
        fn.__queue_parents__ = parents
        return fn

    return mark


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def checkpoint(value=_missing):
    job = _active.get()
    if not job:
        raise RuntimeError("Checkpoints require a running task")
    queue, row = job
    check_cancelled()
    if value is not _missing:
        queue.update(row, checkpoint=encode(value))
    return json.loads(queue.get(row["id"])["checkpoint"])


@dataclass(frozen=True)
class Future:
    queue: "Queue"
    id: str
    jobs: frozenset[str] = frozenset()

    def status(self):
        return self.queue.get(self.id)["state"]

    def progress(self):
        return self.queue.events(self.id)

    def follow(self, *, offset: int = 0, interval: float = 0.2):
        """Replay from a per-job event count, then follow a locally owned job."""
        return self.queue._follow(self.id, offset, interval)

    def cancel(self):
        return self.queue.cancel(self.id)

    def result(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        active = _active.get()
        if active and timeout != 0 and self.queue._same_store(active[0]):
            check_cancelled()
            with self.queue._waiting(active[1], self.id):
                return self._result(end)
        return self._result(end)

    def _result(self, end):
        while True:
            row = self.queue.get(self.id)
            if row["state"] == "done":
                return json.loads(row["result"])
            if row["state"] == "cancelled":
                raise CancelledError()
            if row["state"] in (
                "failed",
                "blocked",
                "uncertain",
                "reconciled",
                "incompatible",
            ):
                raise RuntimeError(row["state"])
            check_cancelled()
            if end is not None and time.monotonic() >= end:
                raise TimeoutError()
            time.sleep(0.02)


class Queue:
    @classmethod
    def provision(cls, path, *, principal: str):
        """Create a new private store once. Never assign an existing file to a caller."""
        if not isinstance(principal, str) or not principal.strip() or not path:
            raise ValueError("Supply a stable principal and an explicit private path")
        location = Path(path).absolute()
        location.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if location.parent.is_symlink():
            raise ValueError("Choose a private database")
        # Publish only a committed binding. A hard link on the same filesystem
        # is atomic and cannot replace a competing creator or an older store.
        with tempfile.TemporaryDirectory(dir=location.parent) as folder:
            pending = Path(folder) / "pending"
            os.close(os.open(pending, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
            db = sqlite3.connect(pending.as_uri() + "?mode=rw", uri=True)
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("create table queue_principal(principal text not null)")
                    db.execute("insert into queue_principal values(?)", (principal,))
            finally:
                db.close()
            os.link(pending, location)
        return cls(location, principal=principal)

    def __init__(self, path=None, *, lease=30, actor="local", principal=None):
        if principal is not None and (
            not isinstance(principal, str) or not principal.strip() or not path
        ):
            raise ValueError("Supply a stable principal and an explicit private path")
        self._principal = principal
        if not isinstance(actor, str) or not actor:
            raise ValueError("Supply a trusted actor")
        self.actor = actor
        if not math.isfinite(lease) or lease <= 0:
            raise ValueError("Choose a positive lease")
        self.lease = lease
        self.path = Path(path or ".hug-tasks/jobs.sqlite3").absolute()
        if principal is None:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("Choose a private database")
        if principal is None:
            os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        self.functions = {}
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS submissions(
                parent TEXT, child TEXT, PRIMARY KEY(parent,child))""")
            db.execute("""CREATE TABLE IF NOT EXISTS waits(
                token TEXT PRIMARY KEY, job TEXT, owner TEXT, target TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS waits_job ON waits(job)")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, name TEXT, request TEXT, dedup TEXT UNIQUE,
            state TEXT, owner TEXT, expires REAL, attempt INTEGER DEFAULT 0,
            available REAL DEFAULT 0, result TEXT, checkpoint TEXT DEFAULT 'null',
            dirty INTEGER DEFAULT 0, cancelled INTEGER DEFAULT 0, policy TEXT)""")
            db.execute(
                "CREATE TABLE IF NOT EXISTS events(job TEXT, stamp REAL, kind TEXT, fraction REAL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS events_job ON events(job)")
            db.execute(
                """CREATE TABLE IF NOT EXISTS timers(name TEXT PRIMARY KEY,
                   due REAL, rule TEXT, revision INTEGER NOT NULL DEFAULT 0)"""
            )
            # Legacy timers recorded an instant but no recurrence or zone.
            # Keep the old due time for review. Never infer a rule from it.
            columns = {col["name"] for col in db.execute("pragma table_info(timers)")}
            if "rule" not in columns:
                db.execute("alter table timers add column rule TEXT")
            if "revision" not in columns:
                db.execute(
                    "alter table timers add column revision INTEGER NOT NULL DEFAULT 0"
                )
            # An earlier poller updates due alone after inserting its graph.
            # Roll back the whole transaction, including those pending jobs.
            db.execute("""create trigger if not exists require_timer_revision
                before update on timers when new.revision != old.revision + 1
                begin select raise(rollback, 'Upgrade the task scheduler before polling'); end""")

        db = self._connect()
        try:
            # SQLite can return BUSY immediately during concurrent journal
            # upgrades, even with a busy timeout. Only retry this pragma.
            deadline = time.monotonic() + 10
            while True:
                try:
                    db.execute("pragma journal_mode=wal").fetchone()
                    break
                except sqlite3.OperationalError as error:
                    if (
                        getattr(error, "sqlite_errorcode", 0) & 0xFF
                        != sqlite3.SQLITE_BUSY
                        or time.monotonic() >= deadline
                    ):
                        raise
                    time.sleep(0.02)
        finally:
            db.close()
        self.outbox = Outbox(self)

    def _connect(self):
        # Never silently recreate a missing database on a retained handle.
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=10)

    def _same_store(self, other):
        return (
            self._principal == other._principal
            and self.path.resolve() == other.path.resolve()
        )

    def _check_principal(self, db):
        # Recheck on every connection, in the same transaction as the operation.
        bound = db.execute(
            "select 1 from sqlite_master where type='table' and name='queue_principal'"
        ).fetchone()
        if not bound:
            if self._principal is None:
                return
        elif self._principal is not None and db.execute(
            "select principal from queue_principal limit 2"
        ).fetchall() == [(self._principal,)]:
            return
        raise PermissionError("Queue principal mismatch")

    @contextmanager
    def transaction(self, *, read=False):
        db = self._connect()
        try:
            with db:
                db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
                self._check_principal(db)
                db.row_factory = sqlite3.Row
                yield db
        finally:
            db.close()

    def register(self, fn, trail=()):
        if fn in trail:
            raise ValueError("Cyclic task dependency")
        policy = getattr(fn, "__queue_task__", None)
        if not policy:
            raise ValueError("Register an explicit @task() function")
        if self.functions.setdefault(policy.name, fn) is not fn:
            raise ValueError(f"Duplicate task {policy.name}")
        for parent in getattr(fn, "__queue_parents__", ()):
            self.register(parent, (*trail, fn))
        return policy

    def submit(self, fn, /, *args, idempotency_key=None, **kwargs):
        return self._submit(fn, {fn: (args, kwargs)}, {}, idempotency_key)

    def submit_inputs(self, fn, values, *, idempotency_key=None):
        """Submit ordered CLI inputs using the public Hug signature."""
        try:
            inputs = bind_inputs(fn, tuple(values))
        except TypeError as error:
            raise ValueError(
                f"Invalid arguments for {fn.__queue_task__.name}: {error}"
            ) from None
        return self._submit(fn, {fn: inputs}, {}, idempotency_key)

    def submit_plan(self, plan, *, idempotency_key=None):
        """Submit a named project DAG, sharing each registered function once."""
        calls = {}
        inputs = {}
        dependencies = {}
        for call in plan:
            fn = self.functions.get(call.function)
            if fn is None:
                raise ValueError(f"Unknown task {call.function} for @{call.name}")
            if fn in inputs:
                raise ValueError(f"Duplicate project task {call.function}")
            calls[call.name] = fn
            inputs[fn] = (call.args, {})
            dependencies[fn] = tuple(calls[name] for name in call.depends)
        if not calls:
            raise ValueError("Empty project plan")
        return self._submit(
            fn, inputs, dependencies, idempotency_key, project="@" + call.name
        )

    def _submit(
        self,
        fn,
        inputs,
        dependencies,
        idempotency_key,
        *,
        project=None,
        transaction=None,
        recurrence=None,
    ):
        order = {}

        def visit(node, trail):
            if node in trail:
                raise ValueError("Cyclic task dependency")
            if node in order:
                return
            self.register(node)
            parents = dict.fromkeys(
                (*getattr(node, "__queue_parents__", ()), *dependencies.get(node, ()))
            )
            for parent in parents:
                visit(parent, (*trail, node))
            args, kwargs = inputs.get(node, ((), {}))
            try:
                if project:
                    args, kwargs = bind_inputs(node, args)
                    inputs[node] = args, kwargs
                validate_call(node, *args, **kwargs)
            except TypeError as error:
                raise ValueError(
                    f"Invalid arguments for {node.__queue_task__.name}: {error}"
                ) from None
            order[node] = parents

        visit(fn, ())

        def pack(value):
            if isinstance(value, Future):
                if not self._same_store(value.queue):
                    raise ValueError("Foreign task future")
                return ["future", value.id]
            return ["value", value]

        if idempotency_key is not None and (
            not isinstance(idempotency_key, str) or not idempotency_key
        ):
            raise ValueError("Supply a nonempty idempotency key")
        if (
            transaction is None
            and idempotency_key
            and idempotency_key.startswith("tick/")
        ):
            raise ValueError("The tick/ prefix is reserved for scheduled jobs")
        with (
            self.transaction() if transaction is None else nullcontext(transaction)
        ) as db:
            active = _active.get()
            if active:
                owner, outer = active
                if not self._same_store(owner):
                    raise ValueError("Nested submissions require the parent database")
                check_cancelled()
                if not db.execute(
                    "select 1 from jobs where id=? and owner=? and state='running' and cancelled=0 and expires>?",
                    (outer["id"], outer["owner"], time.time()),
                ).fetchone():
                    raise CancelledError()
            ids = {}
            for node, prerequisites in order.items():
                policy = node.__queue_task__
                bound = _policy(node)
                if recurrence is not None:
                    bound["schedule"] = [fn.__queue_task__.name, recurrence]
                policy_json = encode(bound)
                parents = [ids[p] for p in prerequisites]
                args, kwargs = inputs.get(node, ((), {}))
                a, k = [pack(x) for x in args], {k: pack(v) for k, v in kwargs.items()}
                request = encode([a, k, parents])
                for tag, value in [*a, *k.values()]:
                    if (
                        tag == "future"
                        and not db.execute(
                            "select 1 from jobs where id=?", (value,)
                        ).fetchone()
                    ):
                        raise ValueError("Unknown future")
                key = (
                    encode(
                        [
                            self.actor,
                            idempotency_key,
                            project or fn.__queue_task__.name,
                            project if project and node is fn else policy.name,
                        ]
                    )
                    if idempotency_key
                    else None
                )
                existing = db.execute(
                    "select * from jobs where dedup=?", (key,)
                ).fetchone()
                if existing:
                    if (
                        existing["request"] != request
                        or existing["policy"] != policy_json
                    ):
                        raise ValueError(
                            "Idempotency key already bound to another request"
                        )
                    ids[node] = existing["id"]
                    continue
                ids[node] = uuid4().hex
                db.execute(
                    "insert into jobs(id,name,request,dedup,state,policy) values(?,?,?,?,'queued',?)",
                    (ids[node], policy.name, request, key, policy_json),
                )
                self.event(db, ids[node], "queued")
            if active:
                db.executemany(
                    "insert or ignore into submissions values(?,?)",
                    [(outer["id"], child) for child in ids.values()],
                )
        return Future(self, ids[fn], frozenset(ids.values()))

    def get(self, job):
        with self.transaction(read=True) as db:
            row = db.execute("select * from jobs where id=?", (job,)).fetchone()
            if not row:
                raise LookupError("Unknown task ID")
            return row

    def list(self):
        with self.transaction(read=True) as db:
            return [
                dict(r)
                for r in db.execute(
                    "select id,name,state,attempt from jobs order by rowid"
                )
            ]

    def activity(self):
        """Read job state and last reported progress together, without replaying history."""
        # A running event starts each attempt with a NULL fraction. A retry
        # waiting in the queue has no new attempt and must not inherit progress.
        with self.transaction(read=True) as db:
            return [
                dict(row)
                for row in db.execute("""
                    SELECT id, name, state, attempt,
                           CASE WHEN state NOT IN ('queued', 'blocked') THEN (
                               SELECT fraction FROM events
                                WHERE job = jobs.id AND kind IN (
                                    'running', 'progress', 'queued', 'manual_retry', 'blocked'
                                )
                                ORDER BY rowid DESC LIMIT 1
                           ) END AS fraction
                      FROM jobs ORDER BY rowid
                """)
            ]

    def event(self, db, job, kind, fraction=None):
        db.execute(
            "insert into events values(?,?,?,?)", (job, time.time(), kind, fraction)
        )

    def events(self, job):
        with self.transaction(read=True) as db:
            return [
                dict(r)
                for r in db.execute(
                    "select stamp,kind,fraction from events where job=? order by rowid",
                    (job,),
                )
            ]

    def _follow(self, job, offset, interval, check=None, *, once=False):
        _validate_follow(offset, interval)
        cursor = None
        while True:
            check_cancelled()
            if check is not None:
                check()
            with self.transaction(read=True) as db:
                row = db.execute("select state from jobs where id=?", (job,)).fetchone()
                if row is None:
                    if check is not None:
                        raise PermissionError("Task access denied")
                    raise ValueError("Unknown job")
                # Resolve the public per-job count once. Never expose a global
                # row number or hold an SQLite transaction across a yield.
                if cursor is None:
                    cursor = 0
                    if offset:
                        anchor = db.execute(
                            "select rowid from events where job=? order by rowid limit 1 offset ?",
                            (job, offset - 1),
                        ).fetchone()
                        if not anchor:
                            raise ValueError("Event offset is past the end of this job")
                        cursor = anchor[0]
                batch = db.execute(
                    "select rowid,stamp,kind,fraction from events where job=? and rowid>? order by rowid limit 128",
                    (job, cursor),
                ).fetchall()
            for cursor, stamp, kind, fraction in batch:
                check_cancelled()
                if check is not None:
                    check()
                offset += 1
                yield {
                    "stamp": stamp,
                    "kind": kind,
                    "fraction": fraction,
                    "offset": offset,
                }
            if once and batch:
                return
            if len(batch) == 128:
                continue
            if row["state"] not in ("queued", "running"):
                return
            if not batch and check is not None:
                # Network observers need a first record at the live edge and
                # regular writes for the transport to notice disconnection.
                check()
                yield {
                    "stamp": time.time(),
                    "kind": "heartbeat",
                    "fraction": None,
                    "offset": offset,
                }
            if once:
                return
            _pause_follow(interval)

    def cancel(self, job):
        with self.transaction() as db:
            changed = db.execute(
                "update jobs set cancelled=1,state=case when state in ('queued','blocked') then 'cancelled' else state end where id=? and state in ('running','queued','blocked') and cancelled=0",
                (job,),
            ).rowcount
            if changed:
                self.event(db, job, "cancel_requested")
                if (
                    db.execute("select state from jobs where id=?", (job,)).fetchone()[
                        0
                    ]
                    == "cancelled"
                ):
                    self.event(db, job, "cancelled")
            return bool(changed)

    def update(self, row, *, event=None, fraction=None, **changes):
        with self.transaction() as db:
            assignments = ",".join(f"{k}=?" for k in changes) or "owner=owner"
            if (
                "expires" not in changes
                and db.execute(
                    "select cancelled from jobs where id=?", (row["id"],)
                ).fetchone()[0]
            ):
                raise CancelledError()
            if not db.execute(
                f"update jobs set {assignments} where id=? and state='running' and owner=? and expires>?",
                (*changes.values(), row["id"], row["owner"], time.time()),
            ).rowcount:
                raise CancelledError()
            if changes.get("state") == "done":
                self.outbox.commit(db, row["id"], _pending.get())
            if event:
                self.event(db, row["id"], event, fraction)

    def _failure(self, db, row, *, lost=False):
        db.execute("delete from waits where job=?", (row["id"],))
        policy = json.loads(row["policy"])
        retry = policy["repeatable"] and row["attempt"] <= policy["retries"]
        # Dispatching another job commits durable work, even if this attempt
        # dies before seeing its result. Retrying could dispatch a second copy.
        submitted = db.execute(
            "select 1 from submissions where parent=?", (row["id"],)
        ).fetchone()
        if row["dirty"] or submitted or lost and not policy["repeatable"]:
            state = "uncertain"
        elif row["cancelled"]:
            state = "cancelled"
        else:
            state = "queued" if retry else "failed"
        delay = min(3600, policy["backoff"] * 2 ** min(row["attempt"] - 1, 20))
        db.execute(
            "update jobs set state=?,available=? where id=?",
            (state, time.time() + delay, row["id"]),
        )
        self.event(db, row["id"], state)

    def reconcile(self, job, *, receipt):
        """Archive a reviewed uncertain attempt without replay or releasing children."""
        if not isinstance(receipt, str) or not receipt.strip():
            raise ValueError("Supply a verified reconciliation receipt")
        with self.transaction() as db:
            if not db.execute(
                "update jobs set state='reconciled',result=? where id=? and state='uncertain'",
                (encode(receipt), job),
            ).rowcount:
                raise ValueError("Only uncertain outcomes can be reconciled")
            self.event(db, job, "reconciled")

    def retry(self, job):
        with self.transaction() as db:
            row = db.execute("select * from jobs where id=?", (job,)).fetchone()
            if (
                not row
                or row["state"] != "failed"
                or row["dirty"]
                or not json.loads(row["policy"])["repeatable"]
            ):
                raise ValueError("Only confirmed repeatable failures can be retried")
            db.execute("update jobs set state='queued', available=0 where id=?", (job,))
            self.event(db, job, "manual_retry")

    @staticmethod
    def _parents(row):
        args, kwargs, parents = json.loads(row["request"])
        return tuple(
            dict.fromkeys(
                [
                    *parents,
                    *(
                        value
                        for tag, value in [*args, *kwargs.values()]
                        if tag == "future"
                    ),
                ]
            )
        )

    @contextmanager
    def _waiting(self, row, target):
        # Record actual waits, not every nested submission. A child may use
        # the parent result if the parent returns without waiting for it.
        job, owner = row["id"], row["owner"]
        token = uuid4().hex
        with self.transaction() as db:
            now = time.time()
            if not db.execute(
                "select 1 from jobs where id=? and state='running' and owner=? and expires>? and cancelled=0",
                (job, owner, now),
            ).fetchone():
                raise CancelledError()
            # Serialize cycle detection and registration across workers.
            pending = [target]
            seen = set()
            while pending:
                key = pending.pop()
                if key == job:
                    raise ValueError("Cyclic task wait")
                if key in seen:
                    continue
                seen.add(key)
                node = db.execute(
                    "select state,request,owner,expires from jobs where id=?", (key,)
                ).fetchone()
                if not node:
                    raise LookupError("Unknown task ID")
                if node["state"] == "queued":
                    pending.extend(self._parents(node))
                elif node["state"] == "running" and node["expires"] > now:
                    pending.extend(
                        wait[0]
                        for wait in db.execute(
                            "select target from waits where job=? and owner=?",
                            (key, node["owner"]),
                        )
                    )
            db.execute("insert into waits values(?,?,?,?)", (token, job, owner, target))
        try:
            yield
        finally:
            with self.transaction() as db:
                db.execute("delete from waits where token=?", (token,))

    def dependencies(self, job):
        """Immediate job IDs only. Never expose inputs through graph inspection."""
        return self._parents(self.get(job))

    def schedule(self, job):
        """Read the foreground scheduler's next poll target for this task name."""
        name = self.get(job)["name"]
        with self.transaction(read=True) as db:
            row = db.execute("select due from timers where name=?", (name,)).fetchone()
            return row["due"] if row else None

    def resume(self, job):
        """Release a never-started blocked job after all its parents succeed."""
        with self.transaction() as db:
            row = db.execute("select * from jobs where id=?", (job,)).fetchone()
            if (
                not row
                or row["state"] != "blocked"
                or row["attempt"]
                or row["cancelled"]
                or row["dirty"]
            ):
                raise ValueError("Only a blocked, unstarted task can resume")
            if not all(
                db.execute(
                    "select 1 from jobs where id=? and state='done'", (parent,)
                ).fetchone()
                for parent in self._parents(row)
            ):
                raise ValueError("All prerequisites must succeed before resuming")
            db.execute("update jobs set state='queued' where id=?", (job,))
            self.event(db, job, "resumed")

    def claim(self, only=None):
        with self.transaction() as db:
            now = time.time()
            for row in db.execute(
                "select * from jobs where state='running' and expires<=?", (now,)
            ).fetchall():
                if only is not None and row["id"] not in only:
                    continue
                self._failure(db, row, lost=True)
            for row in db.execute(
                "select * from jobs where state='queued' and available<=? order by rowid",
                (now,),
            ).fetchall():
                if only is not None and row["id"] not in only:
                    continue
                fn = self.functions.get(row["name"])
                if fn is None:
                    continue
                policy = json.loads(row["policy"])
                binding = policy.pop("schedule", None)
                if binding is not None:
                    # A stale worker can reach claim() without polling a timer.
                    # Leave the entire graph for workers with the right root.
                    root, rule = binding
                    registered = self.functions.get(root)
                    if getattr(registered, "__queue_recurrence__", None) != rule:
                        continue
                if encode(_policy(fn)) != encode(policy):
                    db.execute(
                        "update jobs set state='incompatible' where id=?", (row["id"],)
                    )
                    self.event(db, row["id"], "incompatible")
                    continue
                args, kwargs, _ = json.loads(row["request"])
                refs = self._parents(row)
                deps = {
                    key: db.execute(
                        "select state,result from jobs where id=?", (key,)
                    ).fetchone()
                    for key in refs
                }
                if any(
                    d["state"]
                    in (
                        "failed",
                        "cancelled",
                        "blocked",
                        "uncertain",
                        "reconciled",
                        "incompatible",
                    )
                    for d in deps.values()
                ):
                    db.execute(
                        "update jobs set state='blocked' where id=?", (row["id"],)
                    )
                    self.event(db, row["id"], "blocked")
                    continue
                if any(d["state"] != "done" for d in deps.values()):
                    continue

                def unpack(pair, deps=deps):
                    tag, value = pair
                    return (
                        json.loads(deps[value]["result"]) if tag == "future" else value
                    )

                db.execute(
                    "update jobs set state='running',owner=?,expires=?,attempt=attempt+1 where id=?",
                    (uuid4().hex, now + self.lease, row["id"]),
                )
                self.event(db, row["id"], "running")
                return (
                    db.execute(
                        "select * from jobs where id=?", (row["id"],)
                    ).fetchone(),
                    fn,
                    [unpack(x) for x in args],
                    {k: unpack(v) for k, v in kwargs.items()},
                )

    def run_one(self, only=None):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError(
                "Use await asyncio.to_thread(queue.run_one) in an event loop"
            )
        claimed = self.claim(only)
        if not claimed:
            return False
        row, fn, args, kwargs = claimed
        stop = threading.Event()
        started = time.monotonic()
        timeout = fn.__queue_task__.timeout

        def cancelled():
            current = self.get(row["id"])
            return (
                lost.is_set()
                or current["owner"] != row["owner"]
                or current["cancelled"]
                or current["expires"] <= time.time()
                or (timeout is not None and time.monotonic() - started >= timeout)
            )

        lost = threading.Event()

        def heartbeat():
            delay = self.lease / 3
            expires = row["expires"]
            while not stop.wait(delay):
                try:
                    renewed = time.time() + self.lease
                    self.update(row, expires=renewed)
                    expires = renewed
                    delay = self.lease / 3
                except sqlite3.OperationalError:
                    if time.time() < expires:
                        delay = min(0.05, self.lease / 10)
                        continue
                    lost.set()
                    return
                except (CancelledError, PermissionError):
                    lost.set()
                    return

        def observe(item):
            # in_context preserves the application's authority across threads.
            # A nested submission owns a different lease and its own write guard.
            if _active.get() != (self, row):
                return
            if item["kind"] != "read":
                check_cancelled()
                self.update(row, dirty=1, event="write_intent")

        def report(progress):
            self.update(row, event="progress", fraction=progress.fraction)

        timer = threading.Thread(target=heartbeat, daemon=True)
        timer.start()
        token = _active.set((self, row))
        messages = _pending.set({})
        try:
            with execution(report, cancelled), before_effect(observe):
                check_cancelled()
                result = invoke(fn, *args, **kwargs)
                if inspect.isawaitable(result):
                    result = asyncio.run(result)
                check_cancelled()
                self.update(row, state="done", result=encode(result), event="done")
        except BaseException as error:
            with self.transaction() as db:
                current = db.execute(
                    "select * from jobs where id=? and state='running' and owner=? and expires>?",
                    (row["id"], row["owner"], time.time()),
                ).fetchone()
                if current:
                    self._failure(
                        db,
                        current,
                        lost=lost.is_set() or not isinstance(error, Exception),
                    )
            if not isinstance(error, Exception):
                raise
        finally:
            _pending.reset(messages)
            _active.reset(token)
            stop.set()
            timer.join()
        return True

    def drain(self, workers=1):
        def loop():
            while self.run_one():
                pass

        if workers == 1:
            return loop()
        with ThreadPoolExecutor(workers) as pool:
            list(
                pool.map(
                    lambda work: work(),
                    [in_context(loop) for _ in range(workers)],
                )
            )


_default: dict[Path, Queue] = {}
# A workflow can hold every local worker while waiting for child results.
# Share four workers across all siblings at each local submission depth.
_pool = ThreadPoolExecutor(4)
_driver = ContextVar[ThreadPoolExecutor | None]("local_driver", default=None)
# Drivers keep their executor alive while queued or running. Release idle
# nested pools instead of retaining threads for the deepest workflow seen.
_children: WeakValueDictionary[ThreadPoolExecutor, ThreadPoolExecutor] = (
    WeakValueDictionary()
)
_pools_lock = threading.Lock()


def submit(fn, /, *args, **kwargs):
    if active := _active.get():
        queue = active[0]
    else:
        path = Path.cwd()
        if path not in _default:
            _default.setdefault(path, Queue())
        queue = _default[path]
    future = queue.submit(fn, *args, **kwargs)

    pool = _pool
    if parent := _driver.get():
        with _pools_lock:
            nested = _children.get(parent)
            if nested is None:
                nested = _children[parent] = ThreadPoolExecutor(4)
            pool = nested

    pool.submit(in_context(_drive), pool, future)
    return future


def _drive(pool, future, jobs=None):
    # Each turn runs in a copy of the submitter context, never the context
    # of the preceding driver on this thread.
    _driver.set(pool)
    queue = future.queue
    if jobs is None:
        # Local driving also owns the prerequisite futures passed by the caller.
        # A targeted remote claim still only handles its explicitly authorized ID.
        jobs = set(future.jobs)
        pending = list(jobs)
        while pending:
            for parent in queue.dependencies(pending.pop()):
                if parent not in jobs:
                    jobs.add(parent)
                    pending.append(parent)
    while future.status() in ("queued", "running"):
        if not queue.run_one(jobs):
            # A continuation can depend on its own submitter returning first.
            # Give ready siblings a turn instead of holding a slot indefinitely.
            time.sleep(0.05)
            pool.submit(in_context(_drive), pool, future, jobs)
            return
