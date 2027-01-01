"""Bounded, related collections within a single shared authority document."""

import json
from secrets import randbelow

from . import _unique, store
from ._invariants import evaluate
from ._signatures import _hide_default

_MAX = (1 << 53) - 1


def _id(value):
    if type(value) is not int or not 1 <= value <= _MAX:
        raise ValueError("Expected a positive, exactly representable record ID.")
    return value


def _table(rows, table, key):
    for row in rows:
        if row["id"] == _id(key) and row["table"] == table:
            return row
    raise store.Conflict("That record is unavailable.")


def _links(codec, values, rows):
    # Include the expected creation receipt. Collision with a different
    # parent's key must never turn a failed parent into a valid dependency.
    return {
        field: _table(rows, ref.collection._name, values[field])["origin"]
        for field, ref in codec._references.items()
        if values.get(field) is not None
    }


class Model:
    """A closed set of collections shared with the same household audience."""

    def __init__(self, *collections, unique=None):
        self.tables = {}
        self.types = {}
        self.keys = {}
        if not collections:
            raise ValueError("Choose related collections.")
        for c in collections:
            if (
                not isinstance(c, store._Collection)
                or c._name in self.tables
                or c._record in self.types
                or c._database is not collections[0]._database
                or c._embedded
                or c._reference_owner is not None
                or c._check_update is not None
                or any(k.startswith("_") or _hide_default(k) for k in c._fields)
            ):
                raise TypeError(
                    "Use distinct flat public collections on one store, without owner or update hooks."
                )
            self.tables[c._name] = c
            self.types[c._record] = c
        for c in collections:
            for ref in c._references.values():
                if self.tables.get(ref.collection._name) is not ref.collection:
                    raise ValueError("Include each referenced collection in the model.")
        if unique is not None and type(unique) is not dict:
            raise TypeError("Choose unique reference keys by record type.")
        for record, groups in ({} if unique is None else unique).items():
            if (
                record not in self.types
                or not isinstance(groups, (list, tuple))
                or not groups
            ):
                raise ValueError("Choose unique reference keys for a model record.")
            c = self.types[record]
            for key in groups:
                if (
                    type(key) is not tuple
                    or not key
                    or len(set(key)) != len(key)
                    or not set(key) <= c._references.keys()
                ):
                    raise ValueError(
                        "Use a tuple of distinct reference fields for each unique key."
                    )
                self.keys.setdefault(c._name, []).append(key)
        self._schema = json.dumps(
            {
                "linked_version": 1,
                "tables": {
                    name: {"type": c._record.__name__, "fields": json.loads(c._schema)}
                    for name, c in self.tables.items()
                },
                "unique": self.keys,
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    def check(self, rows, row, previous=None, *, history=False):
        c = self.tables[row["table"]]
        values = c._values(json.dumps(row["values"], allow_nan=False), json.loads)
        for name in c._bounds:
            c._check_bound(name, values[name])
        evaluate(c._requirements, values.__getitem__)
        for field, ref in c._references.items():
            key = values[field]
            if key is None:
                continue
            target = _table(rows, ref.collection._name, key)
            if (
                not history
                and ref.archived
                and target["values"][ref.archived]
                and (previous is None or previous["values"][field] != key)
            ):
                raise store.Conflict("That record is unavailable.")
        _unique.check(
            c,
            values,
            (
                other["values"]
                for other in rows
                if other["table"] == c._name and other["id"] != row["id"]
            ),
        )
        for group in self.keys.get(c._name, ()):
            if any(values[k] is None for k in group):
                continue
            if any(
                other["table"] == c._name
                and other["id"] != row["id"]
                and all(other["values"][k] == values[k] for k in group)
                for other in rows
            ):
                raise store.Conflict("That association already exists.")

    def apply(self, rows, op, now):
        if set(op) != {"token", "table", "values", "id", "revision", "origin", "links"}:
            raise ValueError("Invalid related operation.")
        table, key, revision = op["table"], _id(op["id"]), op["revision"]
        if (
            type(revision) is not int
            or revision < 0
            or table not in self.tables
            or type(op["values"]) is not dict
        ):
            raise ValueError("Invalid related record.")
        current = next((r for r in rows if r["id"] == key), None)
        if revision:
            if (
                not current
                or current["table"] != table
                or current["origin"] != op["origin"]
                or current["revision"] != revision
            ):
                return {"state": "conflict"}
            if not op["values"]:
                raise ValueError("Choose fields to correct.")
        elif current or op["origin"] != op["token"]:
            return {"state": "failed"}
        values = {**(current["values"] if current else {}), **op["values"]}
        row = {
            "table": table,
            "id": key,
            "origin": op["origin"],
            "revision": revision + 1,
            "values": values,
            "recorded": current["recorded"] if current else now,
        }
        self.check(rows, row, current)
        if op["links"] != _links(self.tables[table], op["values"], rows):
            raise store.Conflict("A linked record changed identity.")
        if current:
            rows[rows.index(current)] = row
        else:
            rows.append(row)
        return {"state": "confirmed", "id": key, "revision": revision + 1}


class Collection:
    """Local view of one linked replica, including its provisional creations."""

    def __init__(self, replica, codec):
        self._replica, self._codec = replica, codec
        self._fields, self._optional = codec._fields, codec._optional

    def _snapshot(self, row):
        return store.Snapshot(
            row["id"],
            row["revision"],
            self._codec._decode(json.dumps(row["values"]), json.loads),
        )

    def add(self, record):
        if type(record) is not self._codec._record:
            raise TypeError("Expected the bound record type.")
        key = randbelow(_MAX) + 1
        self._write(key, 0, self._codec._object(record))
        return key

    def update(self, identifier, revision, /, **changes):
        if not changes:
            raise ValueError("Choose fields to correct.")
        for key, v in changes.items():
            self._codec._validate_field(key, v)
        return self._write(
            _id(identifier),
            _id(revision),
            {key: self._codec._wire(key, v) for key, v in changes.items()},
        )

    def _write(self, key, revision, values):
        replica = self._replica
        table = self._codec._name

        def prepare(rows, token):
            origin = _table(rows, table, key)["origin"] if revision else token
            op = {
                "table": table,
                "id": key,
                "revision": revision,
                "origin": origin,
                "values": values,
                "links": _links(self._codec, values, rows),
                "token": token,
            }
            if replica._codec.apply(rows, op, None)["state"] != "confirmed":
                raise store.Conflict("Check the current record and revision.")
            return op

        return replica._queue(prepare)

    def get(self, identifier):
        return self.get_many([identifier])[identifier]

    def get_many(self, ids):
        rows = self._replica._visible()
        result = {}
        for i, key in enumerate(ids):
            if i >= 100:
                raise ValueError("Read at most 100 IDs at a time.")
            result[_id(key)] = self._snapshot(_table(rows, self._codec._name, key))
        return result

    def snapshots(self, cursor=None, limit=20, *, where=None, contains=None):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Use a limit of 1 to 100.")
        rows = self._replica._visible()
        where = {} if where is None else where
        contains = {} if contains is None else contains
        for k, v in where.items():
            self._codec._validate_field(k, v)
        for k, v in contains.items():
            if self._fields.get(k) is not str or type(v) is not str:
                raise ValueError("Choose a text field.")
        result = []
        if cursor is not None and (
            type(cursor) is not str
            or not cursor.isascii()
            or not cursor.isdecimal()
            or len(cursor) > 16
        ):
            raise ValueError("Invalid page position.")
        for row in reversed(rows):
            if row["table"] != self._codec._name:
                continue
            if cursor is not None:
                if str(row["id"]) == cursor:
                    cursor = None
                continue
            item = self._snapshot(row)
            if any(getattr(item.record, k) != v for k, v in where.items()) or any(
                v.casefold() not in (getattr(item.record, k) or "").casefold()
                for k, v in contains.items()
            ):
                continue
            if len(result) == limit:
                return store.Page(result, str(result[-1].id))
            result.append(item)
        if cursor is not None:
            raise ValueError("Reopen the first page.")
        return store.Page(result)
