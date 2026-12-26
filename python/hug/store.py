"""Explicit, append-only dataclass collections for local applications."""

import json
import math
import os
import sys
from bisect import bisect_left
from contextlib import closing
from dataclasses import fields, is_dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Generic, TypeVar, get_type_hints

from ._components import Page

__all__ = ["memory", "sqlite"]

_T = TypeVar("_T")
_SCHEMA_ERROR = (
    "Collection schema changed. Migrate the data or choose a new collection."
)
_INCOMPLETE = "Collection storage is incomplete. Stop writes and check the database against a backup."
_BAD_CURSOR = (
    "Invalid cursor. Start with cursor=None or use this collection's next_cursor."
)


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _validate(kind, value):
    valid = type(value) is kind
    if valid and kind is datetime:
        valid = value.utcoffset() is not None
    elif valid and kind is float:
        valid = math.isfinite(value)
    elif valid and kind is int:
        valid = -(2**63) <= value < 2**63
    if not valid:
        expected = "a timezone-aware datetime" if kind is datetime else kind.__name__
        raise ValueError(f"Invalid record field. Expected {expected}.")


class _Collection(Generic[_T]):
    def __init__(self, database, name: str, record: type[_T]):
        if not isinstance(name, str) or not name:
            raise ValueError("Choose a nonempty collection name.")
        if not isinstance(record, type) or not is_dataclass(record):
            raise TypeError("Bind a dataclass type to this collection.")
        self._database = database
        self._record = record
        self._name = name
        hints = get_type_hints(record)
        self._fields = {f.name: hints[f.name] for f in fields(record)}
        for kind in self._fields.values():
            if kind not in (str, int, float, bool, datetime):
                raise TypeError("Use str, int, float, bool or aware datetime fields.")
        self._schema = json.dumps(
            {key: kind.__name__ for key, kind in self._fields.items()}, sort_keys=True
        )

    def add(self, record: _T) -> int:
        """Commit one snapshot, including private fields, and return its insertion ID."""
        if type(record) is not self._record:
            raise TypeError("Expected the dataclass bound to this collection.")
        data = {}
        for key, kind in self._fields.items():
            value = getattr(record, key)
            _validate(kind, value)
            data[key] = value.isoformat() if kind is datetime else value
        return self._database._add(self._name, self._schema, json.dumps(data))

    def _decode(self, payload, decode):
        try:
            # SQLite can also return bytes. Keep json.loads encoding detection.
            data = (
                decode(payload)
                if type(payload) is str
                else json.loads(payload, object_pairs_hook=_unique_fields)
            )
            if type(data) is not dict or data.keys() != self._fields.keys():
                raise ValueError
            for key, kind in self._fields.items():
                if kind is datetime:
                    data[key] = datetime.fromisoformat(data[key])
                _validate(kind, data[key])
        except (ValueError, TypeError, RecursionError):
            raise ValueError(
                "Invalid stored record. Check the collection schema."
            ) from None
        # A read restores exactly the declared snapshot. Running __init__ or
        # __post_init__ again could transform values or repeat a side effect.
        snapshot = object.__new__(self._record)
        for key, value in data.items():
            object.__setattr__(snapshot, key, value)
        return snapshot

    def recent(self, cursor: str | None = None, limit: int = 20) -> Page[_T]:
        """Read 1–100 snapshots newest first, continuing below the last returned ID."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Choose a limit from 1 to 100.")
        before = None
        if cursor is not None:
            if not (
                type(cursor) is str
                and 0 < len(cursor) <= 19
                and cursor.isascii()
                and cursor.isdecimal()
                and not cursor.startswith("0")
                and int(cursor) < 2**63
            ):
                raise ValueError(_BAD_CURSOR)
            before = int(cursor)
        rows = self._database._recent(self._name, self._schema, before, limit + 1)
        if not rows:
            return Page([])
        next_cursor = str(rows[limit - 1][0]) if len(rows) > limit else None
        # Share the parser across this page only, never across concurrent reads.
        decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
        return Page(
            [self._decode(payload, decode) for _, payload in rows[:limit]], next_cursor
        )


class _Database:
    def collection(self, name: str, record: type[_T]) -> _Collection[_T]:
        """Bind a record definition without creating files or loading data."""
        return _Collection(self, name, record)


class _Memory(_Database):
    def __init__(self):
        self._lock = Lock()
        self._collections = {}
        self._id = 0

    def _add(self, name, schema, payload):
        with self._lock:
            current, rows = self._collections.setdefault(name, (schema, []))
            if current != schema:
                raise ValueError(_SCHEMA_ERROR)
            self._id += 1
            rows.append((self._id, payload))
            return self._id

    def _recent(self, name, schema, before, count):
        with self._lock:
            current, rows = self._collections.get(name, (schema, []))
            if current != schema:
                raise ValueError(_SCHEMA_ERROR)
            end = len(rows)
            if before is not None:
                end = bisect_left(rows, (before,))
                if end == len(rows) or rows[end][0] != before:
                    raise ValueError(_BAD_CURSOR)
            return rows[max(0, end - count) : end][::-1]


class _SQLite(_Database):
    def __init__(self, path):
        self._path = Path(path).resolve()
        if "HUG_INTERNAL_PORT" in os.environ:
            print(f"hug: SQLite database {self._path}", file=sys.stderr)

    @staticmethod
    def _initialized(connection):
        # Check both tables in the caller's transaction. Recreating a missing
        # table could hide surviving records or silently reset their IDs.
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name COLLATE NOCASE IN ('hug_collections', 'hug_records')"
        ).fetchall()
        if len(tables) == 1:
            raise ValueError(_INCOMPLETE)
        return bool(tables)

    @staticmethod
    def _schema(connection, name, schema):
        row = connection.execute(
            "SELECT definition FROM hug_collections WHERE name=?", (name,)
        ).fetchone()
        if row and row[0] != schema:
            raise ValueError(_SCHEMA_ERROR)
        if (
            not row
            and connection.execute(
                "SELECT 1 FROM hug_records WHERE collection=? LIMIT 1", (name,)
            ).fetchone()
        ):
            raise ValueError(_INCOMPLETE)
        return row

    def _add(self, name, schema, payload):
        import sqlite3

        with closing(sqlite3.connect(self._path)) as db, db:
            # Serialize first writers before comparing schemas or adding a row.
            db.execute("BEGIN IMMEDIATE")
            if not self._initialized(db):
                db.execute(
                    "CREATE TABLE hug_collections (name TEXT PRIMARY KEY, definition TEXT NOT NULL)"
                )
                db.execute(
                    "CREATE TABLE hug_records (id INTEGER PRIMARY KEY, collection TEXT NOT NULL, payload TEXT NOT NULL)"
                )
            db.execute(
                "CREATE INDEX IF NOT EXISTS hug_recent ON hug_records(collection, id)"
            )
            if not self._schema(db, name, schema):
                definition = db.execute(
                    "INSERT INTO hug_collections VALUES (?, ?)", (name, schema)
                )
                if definition.rowcount != 1:
                    raise ValueError("SQLite did not insert the collection definition.")
            row = db.execute(
                "INSERT INTO hug_records (collection, payload) VALUES (?, ?)",
                (name, payload),
            )
            # SQLite triggers can silently ignore an insert and leave a stale ID.
            if row.rowcount != 1 or not row.lastrowid:
                raise ValueError("SQLite did not insert the record.")
        return row.lastrowid

    def _recent(self, name, schema, before, count):
        import sqlite3

        def empty():
            if before is not None:
                raise ValueError(_BAD_CURSOR)
            return []

        if not self._path.exists():
            return empty()
        # Even a file removed between the existence check and open must never
        # be recreated by a reader.
        uri = self._path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db, db:
            db.execute("BEGIN")
            if not self._initialized(db) or not self._schema(db, name, schema):
                return empty()
            ceiling = 2**63 - 1
            if before is not None:
                found = db.execute(
                    "SELECT 1 FROM hug_records WHERE collection=? AND id=?",
                    (name, before),
                ).fetchone()
                if not found:
                    raise ValueError(_BAD_CURSOR)
                ceiling = before - 1
            return db.execute(
                "SELECT id, payload FROM hug_records "
                "WHERE collection=? AND id<=? ORDER BY id DESC LIMIT ?",
                (name, ceiling, count),
            ).fetchall()


def memory() -> _Database:
    """Create an empty, isolated, in-memory store."""
    return _Memory()


def sqlite(path: str | Path) -> _Database:
    """Use a local SQLite file, opened lazily relative to the working directory.

    Bind a dataclass to a collection, add snapshots and read newest first.

        posts = hug.store.sqlite("board.sqlite3").collection("posts", Post)
        posts.add(Post(...))
        page = posts.recent(cursor=None, limit=20)

    Private fields are stored too. Choose public columns explicitly in
    hug.table and check permissions in the application's reader and writer.
    """
    return _SQLite(path)
