"""Explicit, local dataclass collections. No routes or publication."""

import json
import math
import os
import sys
from collections.abc import Callable, Iterable, Mapping
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import MISSING, dataclass, field, fields, is_dataclass
from datetime import UTC, date, datetime, time
from enum import EnumType
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock, get_ident
from types import UnionType
from typing import (
    Annotated,
    Generic,
    Literal,
    TypeVar,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)
from weakref import finalize

from hug._check import evaluate
from hug._errors import InputError
from hug._rules import Duration, Email, NonEmpty

from . import _unique
from ._enums import Choices
from ._meaning import Page
from ._record import _plain_fields, _read, _scalar
from ._record_rules import (
    Limits,
    RuleInput,
    record_requirements,
    result_bounds,
    rule_hints,
)
from ._references import Reference
from ._sensitive import _hide_default

__all__ = ["Conflict", "Migration", "Snapshot", "memory", "sqlite"]

_T = TypeVar("_T")
# As in the native binder, so what a form accepts can be kept.
MAX_ITEMS, MAX_ROWS = 128, 32
_SCHEMA_ERROR = (
    "Collection schema changed. Migrate the data or choose a new collection. "
    "Use plan_migration() to check for safe field additions."
)
_INCOMPLETE = "Collection storage is incomplete. Stop writes and check the database against a backup."
_BAD_CURSOR = (
    "Invalid cursor. Start with cursor=None or use this collection's next_cursor."
)
_CONFLICT = "Record unavailable or changed. Refresh and review before trying again."
_MIGRATION_ERROR = "SQLite did not apply exactly the planned migration."


def _schema_hint(exc):
    """Fixed operator advice only for errors raised by this store."""
    if (
        type(exc) is not ValueError
        or len(exc.args) != 1
        or type(exc.args[0]) is not str
    ):
        return None
    tb = exc.__traceback__
    if tb is None:
        return None
    while tb.tb_next:
        tb = tb.tb_next
    code = tb.tb_frame.f_code
    if code is _SQLite._schema.__code__ and exc.args[0] == _SCHEMA_ERROR:
        return (
            "Collection schema changed. Stop writes. Keep the original database and "
            "its sidecars. Verify a backup and review collection.plan_migration() "
            "before changing a copy."
        )
    if (
        code is _SQLite._schema.__code__ or code is _SQLite._initialized.__code__
    ) and exc.args[0] == _INCOMPLETE:
        return (
            "Collection storage is incomplete. Stop writes and compare with "
            "a verified backup."
        )
    return None


class Conflict(LookupError):
    """The requested record or operation no longer matches the stored state."""


@dataclass(frozen=True, slots=True)
class Snapshot(Generic[_T]):
    """A detached record with its insertion ID and observed revision."""

    id: int
    revision: int
    record: _T = field(repr=False)

    def row(
        self, /, *names: str, with_revision: bool = False, **display: object
    ) -> dict[str, object]:
        """Copy selected public scalar fields and explicit display values.

        item.row("title", with_revision=True, status="Ready") includes entry
        and revision. It never fetches relationships or grants edit access.
        """
        if type(with_revision) is not bool:
            raise TypeError("Choose True or False for with_revision.")
        if not names and not display:
            raise ValueError("Select at least one field or display value.")
        result = (
            {"entry": _positive(self.id), "revision": _positive(self.revision)}
            if with_revision
            else {}
        )
        columns = (*names, *display)
        if any(
            type(name) is not str
            or not name.isidentifier()
            or name.startswith("_")
            or _hide_default(name)
            for name in columns
        ):
            raise ValueError("Choose public, nonsensitive row columns.")
        if len(set(columns)) != len(columns) or not result.keys().isdisjoint(columns):
            raise ValueError("Choose each row column only once.")
        record = type(self.record)
        declared = {f.name for f in fields(record)}
        if not declared.issuperset(names):
            raise ValueError("Select declared dataclass fields.")
        _plain_fields(record, names)
        for name in names:
            result[name] = _read(self.record, name, "row")
        result.update(display)
        for value in result.values():
            kind = type(value)
            if value is None:
                continue
            if (
                kind is not str
                and kind is not int
                and kind is not bool
                and kind is not float
            ):
                raise ValueError(
                    "Use plain text, numbers, booleans or None. Format other row values explicitly."
                )
            _scalar(value, kind, "row")
        return result


@dataclass(frozen=True, slots=True)
class Migration:
    """Fields to add, extend or link, in order, and records to check."""

    fields: tuple[str, ...]
    records: int


@contextmanager
def _private_copy(target):
    """Publish a complete file without replacing an existing destination."""
    sidecars = ("-journal", "-wal", "-shm")
    if target.name.lower().endswith(sidecars):
        raise ValueError("Choose a name distinct from SQLite sidecar files.")
    with TemporaryDirectory(dir=target.parent) as folder:
        temp = Path(folder) / "copy"
        temp.touch(mode=0o600, exist_ok=False)
        yield temp
        for suffix in sidecars:
            if os.path.lexists(str(target) + suffix):
                raise FileExistsError("Choose a name without SQLite sidecar files.")
        os.link(temp, target)


def _check_receipt(receipt, name, declarations):
    try:
        if type(receipt) is not str:
            raise ValueError
        key = json.loads(receipt)
        if (
            type(key) is not list
            or len(key) != 2
            or key[0] not in declarations
            or (name and key[0] != name)
            or type(key[1]) is not str
            or not 1 <= len(key[1]) <= 128
            or json.dumps(key) != receipt
        ):
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        raise ValueError("Invalid stored operation receipt.") from None


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _more_choices(previous, current):
    if type(previous) is not dict or type(current) is not dict:
        return False
    options = previous.get("choices")
    return (
        previous.keys() == current.keys() == {"type", "choices"}
        and previous["type"] == current["type"]
        and type(options) is list
        and bool(options)
        and all(type(value) is str for value in options)
        and sorted(set(options)) == options
        and set(options) < set(current["choices"])
    )


def _positive(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError("Use a positive stored ID or revision.")
    return value


def _cursor_id(value):
    if (
        type(value) is str
        and 0 < len(value) <= 19
        and value.isascii()
        and value.isdecimal()
        and not value.startswith("0")
        and int(value) < 2**63
    ):
        return int(value)
    raise ValueError(_BAD_CURSOR)


def _comparable(value):
    # A repeated wall time may have two offsets in the same zone. Python
    # ignores fold when both operands share a tzinfo object.
    if type(value) is datetime:
        return value - datetime(1970, 1, 1, tzinfo=UTC)
    return value


def _validate(kind, value):
    valid = type(value) is kind
    if valid and kind is datetime:
        valid = value.utcoffset() is not None
    elif valid and kind is time:
        if value.tzinfo is not None or value.fold:
            raise ValueError("Use a local wall time without an offset or fold.")
    elif valid and kind is float:
        valid = math.isfinite(value)
    elif valid and kind is int:
        valid = -(2**63) <= value < 2**63
    if not valid:
        expected = "a timezone-aware datetime" if kind is datetime else kind.__name__
        raise ValueError(f"Invalid record field. Expected {expected}.")


def _stored_type(hint):
    """Read Annotated on either side of a nullable scalar."""
    metadata = []
    nullable = False
    while True:
        origin = get_origin(hint)
        if origin is Annotated:
            hint, *extra = get_args(hint)
            metadata.extend(extra)
        elif origin in (Union, UnionType):
            args = get_args(hint)
            if len(args) != 2 or type(None) not in args:
                break
            hint = next(arg for arg in args if arg is not type(None))
            nullable = True
        else:
            break
    unique = [item for item in metadata if isinstance(item, _unique.Unique)]
    if unique and (hint is not str or len(unique) != 1):
        raise TypeError("Use one hug.Unique() on a stored str or nullable str.")
    metadata = [m for m in metadata if not isinstance(m, _unique.Unique)]
    refs = [item for item in metadata if isinstance(item, Reference)]
    if refs and (hint is not int or len(metadata) != 1):
        raise TypeError("Use one Reference on a stored int or nullable int.")
    formats = [m for m in metadata if isinstance(m, (Email, NonEmpty))]
    if formats:
        if hint is not str or len([m for m in metadata if not isinstance(m, str)]) != 1:
            raise TypeError("Use one Email or NonEmpty rule on a stored string.")
        kind = "email" if isinstance(formats[0], Email) else "nonempty"
        rule = Limits("str", None, text_format=kind)
    else:
        bounds = result_bounds(Annotated[hint, *metadata]) if metadata else None
        rule = bounds[0] if bounds else None
    unit = next((item.unit for item in metadata if isinstance(item, Duration)), None)
    return hint, nullable, refs[0] if refs else None, rule, unit, unique


class _RecordShape(Generic[_T]):
    """A fixed value schema. Embedded records never acquire collection access."""

    def __init__(self, record: type[_T], parents=(), *, row=False, budget=None):
        # Shared across siblings to bound even shallow, branching schemas.
        if budget is None:
            budget = iter(range(512))
        if next(budget, None) is None:
            raise TypeError("Use at most 512 record shapes in a stored value.")
        if record in parents or len(parents) >= 4:
            raise TypeError("Use at most four record levels and no recursive fields.")
        self._record = record
        self._embedded = {}
        _plain_fields(record, (f.name for f in fields(record)))
        hints = get_type_hints(record, include_extras=True)
        self._references = {}
        self._unique = {}
        self._bounds = {}
        self._enums = {}
        self._literals = {}
        self._fields = {}
        self._optional = set()
        schema = self._definition = {}
        for f in fields(record):
            kind, nullable, reference, rule, unit, unique = _stored_type(hints[f.name])
            if unique:
                if parents:
                    raise TypeError("Declare Unique on the collection record.")
                self._unique[f.name] = unique[0]
            choices = None
            if nullable:
                self._optional.add(f.name)
            if reference is not None and parents:
                raise TypeError(
                    "Declare a Reference on the collection record, not an embedded value."
                )
            repeated = get_origin(kind) is list
            if repeated or (isinstance(kind, type) and is_dataclass(kind)):
                if row:
                    raise TypeError("Use only scalar fields in a repeated record.")
                if repeated:
                    args = get_args(kind)
                    if len(args) != 1:
                        raise TypeError("Choose list[str] or list[Record].")
                    kind = args[0]
                if repeated and kind is str:
                    child = None
                elif isinstance(kind, type) and is_dataclass(kind):
                    child = _RecordShape(
                        kind, (*parents, record), row=repeated, budget=budget
                    )
                else:
                    raise TypeError("Choose list[str] or list[Record].")
                self._fields[f.name] = list if repeated else kind
                self._embedded[f.name] = child
                schema[f.name] = {
                    "type": ("list" if repeated else "record")
                    + ("?" if nullable else ""),
                    "value": "str" if child is None else child._definition,
                }
                continue
            if get_origin(kind) is Literal:
                options = get_args(kind)
                if not options or not all(type(value) is str for value in options):
                    raise TypeError("Use string Literal choices.")
                self._literals[f.name] = frozenset(options)
                description = "literal"
                choices = sorted(self._literals[f.name])
                kind = str
            elif isinstance(kind, EnumType):
                self._enums[f.name] = Choices(kind, f.name)
                description = "enum"
                choices = sorted(self._enums[f.name].members)
            elif kind in (str, int, float, bool, date, datetime, time):
                description = kind.__name__ if unit is None else f"duration:{unit}"
            else:
                raise TypeError(
                    "Use str, int, float, bool, date, local time, aware datetime, string Enum, dataclass, list[str] or list[Record] fields, optionally nullable."
                )
            self._fields[f.name] = kind
            schema[f.name] = description + ("?" if nullable else "")
            if unique:
                schema[f.name] = {"type": schema[f.name], "unique": unique[0].schema()}
            if choices is not None:
                schema[f.name] = {"type": schema[f.name], "choices": choices}
            if reference is not None:
                self._references[f.name] = reference
            if rule is not None:
                self._bounds[f.name] = rule

        self._requirements = record_requirements(
            record,
            {f.name for f in fields(record) if f.init and f.name not in self._embedded},
        )

        self._has_rules = bool(self._requirements) or any(
            child is not None and child._has_rules for child in self._embedded.values()
        )
        if self._requirements:
            # Validate built-in rule compatibility without calling a constructor.
            inputs = {}
            for f in fields(record):
                key = f.name
                enum = self._enums.get(key)
                choices = enum.members if enum else self._literals.get(key, ())
                kind = "str" if enum else self._fields[key].__name__
                inputs[key] = RuleInput(kind, choices, f.default, key in self._optional)
            rule_hints([("", self._requirements)], inputs)

    def _validate_field(self, key, value):
        if key not in self._fields:
            raise ValueError("Choose a declared record field.")
        if value is not None or key not in self._optional:
            _validate(self._fields[key], value)
            if key in self._literals and value not in self._literals[key]:
                raise ValueError("Expected a declared Literal choice.")

    def _wire(self, key, value):
        if key in self._embedded and value is not None:
            child = self._embedded[key]
            if self._fields[key] is list:
                self._check_list(value, child)
                return [child._object(item) for item in value] if child else list(value)
            return child._object(value)
        if key in self._enums and value is not None:
            return self._enums[key].encode(value)
        return value.isoformat() if isinstance(value, (date, time)) else value

    @staticmethod
    def _check_list(value, child, *, encoded=False):
        limit = MAX_ROWS if child is not None else MAX_ITEMS
        expected = str if child is None else (dict if encoded else child._record)
        if (
            type(value) is not list
            or len(value) > limit
            or any(type(item) is not expected for item in value)
        ):
            raise ValueError(
                f"Expected a list of up to {limit} {expected.__name__} items."
            )

    def _object(self, record):
        data = {}
        for key in self._fields:
            value = _read(record, key, "stored record")
            self._validate_field(key, value)
            data[key] = self._wire(key, value)
        return data

    def _check_bound(self, key, value):
        rule = self._bounds.get(key)
        if rule is not None and value is not None and not rule.accepts(value):
            if key.startswith("_"):
                raise ValueError("Private record field outside its bounds.")
            raise InputError(key, f"Must be {rule.requirement()}.")

    def _check_embedded(self, data):
        for key, child in self._embedded.items():
            if child is None or data[key] is None:
                continue
            repeated = self._fields[key] is list
            for value in data[key] if repeated else (data[key],):
                nested = {
                    name: _read(value, name, "stored record") for name in child._fields
                }
                try:
                    for name in child._bounds:
                        child._check_bound(name, nested[name])
                    child._check_embedded(nested)
                    evaluate(child._requirements, nested.__getitem__)
                except InputError as error:
                    if key.startswith("_"):
                        raise ValueError("Private record failed a rule.") from None
                    field = key if repeated else f"{key}.{error.field}"
                    raise InputError(field, error.message) from None

    def _values(self, payload, decode, additions=None):
        try:
            # SQLite can also return bytes. Keep json.loads encoding detection.
            data = (
                decode(payload)
                if type(payload) is str
                else json.loads(payload, object_pairs_hook=_unique_fields)
            )
            if type(data) is not dict:
                raise ValueError
            if additions:
                if not data.keys().isdisjoint(additions):
                    raise ValueError
                data.update(additions)
            return self._from_object(data)
        except (ValueError, TypeError, RecursionError):
            raise ValueError(
                "Invalid stored record. Check the collection schema."
            ) from None

    def _decode(self, payload, decode):
        return self._restore(self._values(payload, decode))

    def _restore(self, data):
        # A read restores exactly the declared snapshot. Running __init__ or
        # __post_init__ again could transform values or repeat a side effect.
        _plain_fields(self._record, data)
        snapshot = object.__new__(self._record)
        for key, value in data.items():
            object.__setattr__(snapshot, key, value)
        return snapshot

    def _from_object(self, data):
        if type(data) is not dict or data.keys() != self._fields.keys():
            raise ValueError
        for key, kind in self._fields.items():
            value = data[key]
            if value is not None:
                if kind in (date, datetime, time):
                    data[key] = kind.fromisoformat(value)
                elif key in self._enums:
                    data[key] = self._enums[key].decode(value)
                elif key in self._embedded:
                    child = self._embedded[key]
                    if kind is list:
                        self._check_list(value, child, encoded=True)
                        if child is not None:
                            data[key] = [
                                child._restore(child._from_object(item))
                                for item in value
                            ]
                    else:
                        data[key] = child._restore(child._from_object(value))
            self._validate_field(key, data[key])
        return data


class _Collection(_RecordShape[_T]):
    def __init__(
        self, database, name: str, record: type[_T], check_update, reference_owner
    ):
        if not isinstance(name, str) or not name:
            raise ValueError("Choose a nonempty collection name.")
        if not isinstance(record, type) or not is_dataclass(record):
            raise TypeError("Bind a dataclass type to this collection.")
        if check_update is not None and not callable(check_update):
            raise TypeError(
                "Use a function to check the previous and proposed records."
            )
        self._database = database
        self._name = name
        self._check_update = check_update
        super().__init__(record)
        self._reference_owner = reference_owner
        schema = self._definition
        scoped = False
        for key, ref in self._references.items():
            target = ref.collection
            if (
                not isinstance(target, _Collection)
                or target._database is not database
                or target._name == name
            ):
                raise ValueError(
                    "Reference another collection on the same store handle."
                )
            if ref.owner is not None:
                scoped = True
                if (
                    type(reference_owner) is not str
                    or reference_owner in self._optional
                    or self._fields.get(reference_owner)
                    is not target._fields[ref.owner]
                ):
                    raise ValueError(
                        "Choose reference_owner matching the target owner's type on a non-null field."
                    )
            schema[key] = {
                "type": schema[key],
                "reference": target._name,
                **({"archived": ref.archived} if ref.archived is not None else {}),
                "owner": ref.owner,
                "source_owner": reference_owner if ref.owner is not None else None,
            }
        if not scoped and reference_owner is not None:
            raise ValueError("Use reference_owner only with an owner-scoped Reference.")
        self._schema = json.dumps(schema, sort_keys=True)

    def _encode(self, record):
        return json.dumps(self._object(record), sort_keys=True)

    def add(self, record: _T, *, operation: str | None = None) -> int:
        """Commit one snapshot. An optional operation key identifies an exact replay."""
        if type(record) is not self._record:
            raise TypeError("Expected the dataclass bound to this collection.")
        if operation is not None and (
            type(operation) is not str or not 1 <= len(operation) <= 128
        ):
            raise ValueError("Choose an operation key of 1 to 128 characters.")
        return self._database._add(
            self._name,
            self._schema,
            self._encode(record),
            operation,
            self._check_payload,
        )

    def _check_payload(self, db, payload, previous=None, identifier=None):
        if db is not None and self._unique:
            rows = db.execute(
                "SELECT payload FROM hug_records WHERE collection=? AND id IS NOT ?",
                (self._name, identifier),
            )
            _unique.check(
                self, json.loads(payload), (json.loads(row[0]) for row in rows)
            )
        if self._requirements or self._references or self._bounds or self._embedded:
            # Check exactly what will be stored, after stale/replay checks.
            self._check_write(db, self._values(payload, json.loads), previous)

    def _check_write(self, db, data, previous=None):
        for key in self._bounds:
            self._check_bound(key, data[key])
        self._check_links(db, data, previous)
        self._check_embedded(data)
        evaluate(self._requirements, data.__getitem__)

    def _check_links(self, db, data, previous=None):
        # A selection made during form validation may already be stale.
        # Inspect the target on the writer's connection without constructors.
        for key, ref in self._references.items():
            identifier = data[key]
            if identifier is None:
                continue
            if identifier < 1:
                raise Conflict(_CONFLICT)
            target = ref.collection
            _, payload = self._database._lookup(
                db, target._name, target._schema, identifier
            )
            # Archived targets can remain on historical rows. Always recheck
            # ownership, even when the target identity has not changed.
            selecting = previous is None or previous.get(key) != identifier
            if ref.owner is not None or (ref.archived is not None and selecting):
                values = target._values(
                    payload, json.JSONDecoder(object_pairs_hook=_unique_fields).decode
                )
                if ref.archived is not None and selecting and values[ref.archived]:
                    raise Conflict(_CONFLICT)
                if (
                    ref.owner is not None
                    and data[self._reference_owner] != values[ref.owner]
                ):
                    raise Conflict(_CONFLICT)

    def _restrict_links(self, db, identifier, changes=None):
        # Read persisted declarations even if this writer has never opened
        # the referring collections. Scan rows only for deletion or owner changes.
        decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
        try:
            for name, definition in db.execute(
                "SELECT name, definition FROM hug_collections"
            ):
                schema = decode(definition)
                if type(schema) is not dict:
                    raise ValueError
                keys = [
                    key
                    for key, spec in schema.items()
                    if isinstance(spec, dict)
                    and spec.get("reference") == self._name
                    and (changes is None or spec["owner"] in changes)
                ]
                if keys:
                    for (payload,) in db.execute(
                        "SELECT payload FROM hug_records WHERE collection=?", (name,)
                    ):
                        row = decode(payload)
                        if any(row[key] == identifier for key in keys):
                            raise Conflict(
                                "Unlink dependent records before removing this record or changing its owner."
                            )
        except (KeyError, ValueError, TypeError, RecursionError):
            raise ValueError(_INCOMPLETE) from None

    def _migration(self, db, link, unique):
        if unique is not None and (
            type(unique) is not str or unique not in self._unique or link is not None
        ):
            raise ValueError("Choose one declared Unique field without other changes.")
        if link is not None and (type(link) is not str or link not in self._references):
            raise ValueError("Choose a declared Reference field to link.")
        if db is None or not self._database._initialized(db):
            raise ValueError("Choose an existing collection to migrate.")
        row = self._database._schema(db, self._name, None)
        if not row:
            raise ValueError("Choose an existing collection to migrate.")
        if row[0] == self._schema:
            return Migration((), 0), {}
        try:
            before = json.loads(row[0], object_pairs_hook=_unique_fields)
            if type(before) is not dict or json.dumps(before, sort_keys=True) != row[0]:
                raise ValueError
        except (ValueError, TypeError, RecursionError):
            raise ValueError(_INCOMPLETE) from None
        after = json.loads(self._schema)
        if unique is not None:
            if before != {**after, unique: after[unique]["type"]}:
                raise ValueError("Add uniqueness to one existing text field at a time.")
            seen = set()
            decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
            for (payload,) in db.execute(
                "SELECT payload FROM hug_records WHERE collection=?", (self._name,)
            ):
                value = self._values(payload, decode)[unique]
                if value is not None:
                    key = self._unique[unique].key(value)
                    if key in seen:
                        raise ValueError(
                            f"{unique}: resolve duplicate values before adding uniqueness."
                        )
                    seen.add(key)
        elif link is not None:
            # Never implicitly change nullability, retarget an existing link,
            # or combine an access change with an unrelated schema change.
            existing = before.get(link)
            adding_archive = (
                "archived" in after[link]
                and isinstance(existing, dict)
                and "archived" not in existing
                and {**existing, "archived": after[link]["archived"]} == after[link]
            )
            if before != {**after, link: after[link]["type"]} and not (
                adding_archive and before == {**after, link: existing}
            ):
                raise ValueError(
                    "Link one existing integer field at a time without other schema changes."
                )
        elif any(
            key not in after
            or (after[key] != kind and not _more_choices(kind, after[key]))
            for key, kind in before.items()
        ):
            raise ValueError(
                "Only field additions and expanded choices are supported by default. For an integer Reference, "
                "review plan_migration(link='field'). For a rename, removal or type "
                "change, transform a separate copy and verify it before switching."
            )
        additions = {}
        for f in fields(self._record):
            if f.name in before:
                continue
            if f.name in self._unique:
                raise ValueError(
                    "Add the field first, then plan uniqueness separately."
                )
            value = f.default
            if value is MISSING:
                if (
                    f.default_factory is not MISSING
                    or not f.init
                    or f.name not in self._optional
                ):
                    raise ValueError(
                        "Give each new field a constant default or make it nullable. "
                        "A migration cannot infer generated values or run a factory."
                    )
                value = None
            if f.name in self._embedded and value is not None:
                raise ValueError(
                    "Use a nullable embedded field with a None default for an addition."
                )
            self._validate_field(f.name, value)
            self._check_bound(f.name, value)
            additions[f.name] = self._wire(f.name, value)
        (count,) = db.execute(
            "SELECT COUNT(*) FROM hug_records WHERE collection=?", (self._name,)
        ).fetchone()
        changed = tuple(key for key in self._fields if before.get(key) != after[key])
        return Migration(changed, count), additions

    def plan_migration(
        self, *, link: str | None = None, unique: str | None = None
    ) -> Migration:
        """Check the declared change without writing or running record rules.

        For unique="field", scan existing values for duplicates.
        For link="field", check existing IDs and declared owners against
        the current database. The migration repeats this check under lock.
        """
        with self._database._transaction() as db:
            plan, _ = self._migration(db, link, unique)
            if link is not None and plan.fields:
                decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
                for (payload,) in db.execute(
                    "SELECT payload FROM hug_records WHERE collection=?", (self._name,)
                ):
                    data = self._values(payload, decode)
                    self._check_links(
                        db, data, {k: v for k, v in data.items() if k != link}
                    )
            return plan

    def migrate(
        self,
        *,
        backup: str | Path | None = None,
        check_requirements: bool = False,
        link: str | None = None,
        unique: str | None = None,
    ) -> Migration:
        """Backfill nullable or constant fields and allow extra choices in one transaction.

        Use unique="field" to add one unique text key after reviewing duplicates.
        Use link="field" on its own to turn a stored integer into a declared
        Reference or add its archive flag while all linked targets are active.
        Keep the same integer values, nullability and revisions.
        For a file, choose a new private path for a complete backup. In memory,
        omit backup. A matching collection needs no changes or backup.
        For records with hug.require, approve checking every existing row
        explicitly with check_requirements=True.
        """
        _outside_batch()
        with self._database._transaction(write=True) as db:
            plan, additions = self._migration(db, link, unique)
            if not plan.fields:
                return plan
            if plan.records and self._has_rules and check_requirements is not True:
                raise ValueError(
                    "Review the record rules before migrating. Use check_requirements=True "
                    "to run them on each backfilled record."
                )
            if self._database._path is not None:
                if backup is None:
                    raise ValueError("Choose a new backup path before migrating.")
                # BEGIN IMMEDIATE excludes competing writers. Back up from a
                # separate reader before this transaction makes its first change.
                self._database.backup(backup)
            elif backup is not None:
                raise ValueError("Omit backup for an in-memory migration.")
            before = db.total_changes
            decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
            last = checked = changed = 0
            revision = self._database._revision(db)
            while rows := db.execute(
                f"SELECT id, {revision}, payload FROM hug_records "
                "WHERE collection=? AND id>? ORDER BY id LIMIT 100",
                (self._name, last),
            ).fetchall():
                for identifier, version, payload in rows:
                    last = _positive(identifier)
                    _positive(version)
                    data = self._values(payload, decode, additions)
                    # Existing links survive a later archive. Check new links
                    # and backfilled reference values like new assignments.
                    previous = {k: v for k, v in data.items() if k not in plan.fields}
                    self._check_write(db, data, previous)
                    checked += 1
                    if link is not None or unique is not None:
                        continue
                    encoded = json.dumps(
                        {key: self._wire(key, value) for key, value in data.items()},
                        sort_keys=True,
                    )
                    update = db.execute(
                        "UPDATE hug_records SET payload=? WHERE collection=? AND id=?",
                        (encoded, self._name, identifier),
                    )
                    changed += 1
                    # Stop at the first ignored update or extra trigger write.
                    # A trigger might keep appending rows ahead of this scan.
                    if update.rowcount != 1 or db.total_changes != before + changed:
                        raise ValueError(_MIGRATION_ERROR)
            schema = db.execute(
                "UPDATE hug_collections SET definition=? WHERE name=?",
                (self._schema, self._name),
            )
            if (
                schema.rowcount != 1
                or checked != plan.records
                or db.total_changes != before + changed + 1
            ):
                raise ValueError(_MIGRATION_ERROR)
        return plan

    def get(self, identifier: int) -> Snapshot[_T]:
        """Read one current snapshot or raise Conflict."""
        _positive(identifier)
        with self._database._transaction() as db:
            revision, payload = self._database._lookup(
                db, self._name, self._schema, identifier
            )
            decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
            return Snapshot(identifier, revision, self._decode(payload, decode))

    def get_many(
        self, ids: Iterable[int], *, where: Mapping[str, object] | None = None
    ) -> dict[int, Snapshot[_T]]:
        """Read up to 100 IDs in one snapshot, keyed in first-request order.

        Raise Conflict for a missing or filtered-out record. As with snapshots,
        choose any required owner filter from the trusted application context.
        """
        if isinstance(ids, (str, bytes, bytearray, memoryview)):
            raise TypeError("Supply an iterable of integer record IDs.")
        if where is not None and not isinstance(where, Mapping):
            raise TypeError("Supply field equality filters as a mapping.")
        requested = {}
        for index, identifier in enumerate(ids):
            if index == 100:
                raise ValueError("Read at most 100 IDs at a time, including repeats.")
            requested[_positive(identifier)] = None
        with self._matching(where, None, None, ids=tuple(requested)) as matches:
            found = {
                identifier: Snapshot(identifier, revision, self._restore(data))
                for identifier, revision, data in matches
            }
        if found.keys() != requested.keys():
            raise Conflict(_CONFLICT)
        return {identifier: found[identifier] for identifier in requested}

    def update(self, identifier: int, revision: int, /, **changes) -> Snapshot[_T]:
        """Apply named fields to the observed revision, checking the transition once."""
        if not changes:
            raise ValueError("Choose at least one field to change.")
        for key, value in changes.items():
            self._validate_field(key, value)
        _positive(revision)
        _positive(revision + 1)
        decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
        with self._database._edit(self._name, self._schema, identifier, revision) as (
            db,
            payload,
        ):
            original = self._values(payload, decode)
            previous = self._restore(original)
            proposed = self._decode(payload, decode)
            for key, value in changes.items():
                object.__setattr__(proposed, key, value)
            encoded = self._encode(proposed)
            self._check_payload(db, encoded, original, identifier)
            if self._embedded:
                # The check and result see an independent copy, never the
                # caller's mutable inputs. Do not call a record's __eq__.
                proposed = self._decode(encoded, decode)
            changed = {
                k
                for k, v in changes.items()
                if k not in self._embedded and original[k] != v
            }
            if changed:
                self._restrict_links(db, identifier, changed)
            before = db.total_changes
            row = db.execute(
                "UPDATE hug_records SET payload=?, revision=revision+1 "
                "WHERE collection=? AND id=? AND revision=?",
                (encoded, self._name, identifier, revision),
            )
            if row.rowcount != 1 or db.total_changes != before + 1:
                raise ValueError("SQLite did not update exactly one record.")
            if self._check_update is not None:
                if self._check_update(previous, proposed) is not None:
                    raise TypeError(
                        "A transition check must raise on refusal or return None."
                    )
                if self._encode(proposed) != encoded:
                    raise ValueError(
                        "A transition check must not change the proposed record."
                    )
        return Snapshot(identifier, revision + 1, proposed)

    def delete(self, identifier: int, revision: int) -> None:
        """Remove one observed revision. Keep the ID reserved, even on legacy files."""
        with self._database._edit(self._name, self._schema, identifier, revision) as (
            db,
            _,
        ):
            self._restrict_links(db, identifier)
            # Empty collection names cannot be bound. Retain just a vacant
            # slot so SQLite's INTEGER PRIMARY KEY never reuses the latest ID.
            before = db.total_changes
            row = db.execute(
                "UPDATE hug_records SET collection='', payload='' "
                "WHERE collection=? AND id=? AND revision=?",
                (self._name, identifier, revision),
            )
            if row.rowcount != 1 or db.total_changes != before + 1:
                raise ValueError("SQLite did not remove exactly one record.")

    def recent(
        self,
        cursor: str | None = None,
        limit: int = 20,
        *,
        where=None,
        between=None,
        contains=None,
        order_by: str | None = None,
        oldest_first: bool = False,
    ) -> Page[_T]:
        """Read 1–100 records, newest first. See snapshots for sorting."""
        page = self.snapshots(
            cursor,
            limit,
            where=where,
            between=between,
            contains=contains,
            order_by=order_by,
            oldest_first=oldest_first,
        )
        return page.map(lambda item: item.record)

    def snapshots(
        self,
        cursor: str | None = None,
        limit: int = 20,
        *,
        where=None,
        between=None,
        contains=None,
        order_by: str | None = None,
        oldest_first: bool = False,
    ) -> Page[Snapshot[_T]]:
        """Match equality, half-open ranges and casefolded text before paging.

        Use order_by="started" for event time instead of insertion order.
        Default descending, oldest_first=True for ascending. Nulls sort last.
        Keep filters and order fixed across pages. Restart if the boundary
        record was changed or deleted. Field ordering scans all matching rows.
        """
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Choose a limit from 1 to 100.")
        if type(oldest_first) is not bool:
            raise ValueError("Choose True or False for oldest_first.")
        if order_by is not None:
            if (
                type(order_by) is not str
                or order_by not in self._fields
                or order_by in self._embedded
                or order_by in self._enums
            ):
                raise ValueError("Choose a declared scalar field for order_by.")
            return self._ordered_page(
                order_by, oldest_first, cursor, limit, where, between, contains
            )
        boundary = None if cursor is None else _cursor_id(cursor)
        items = []
        with self._matching(
            where, between, contains, boundary, oldest_first, limit + 1
        ) as matches:
            for identifier, revision, data in matches:
                if len(items) == limit:
                    return Page(items, str(items[-1].id))
                items.append(Snapshot(identifier, revision, self._restore(data)))
        return Page(items)

    def _ordered_page(self, field, ascending, cursor, limit, where, between, contains):
        from heapq import nlargest, nsmallest

        # Never include the sort value in a cursor. Re-read its boundary row
        # under the same filters and snapshot, including the actor scope.
        prefix = f"{tuple(self._fields).index(field)}{'a' if ascending else 'd'}."
        anchor = None
        if cursor is not None:
            if (
                type(cursor) is not str
                or len(cursor) > 64
                or not cursor.startswith(prefix)
            ):
                raise ValueError(_BAD_CURSOR)
            pair = cursor[len(prefix) :].split(".")
            if len(pair) != 2:
                raise ValueError(_BAD_CURSOR)
            anchor = tuple(map(_cursor_id, pair))

        def key(row):
            value = row[2][field]
            return (
                value is None if ascending else value is not None,
                _comparable(value),
                row[0],
            )

        select = nsmallest if ascending else nlargest
        after = (anchor, key, ascending) if anchor else None
        with self._matching(where, between, contains, after=after) as matches:
            rows = select(limit + 1, matches, key=key)
        items = [Snapshot(i, rev, self._restore(data)) for i, rev, data in rows[:limit]]
        if len(rows) > limit:
            return Page(items, f"{prefix}{items[-1].id}.{items[-1].revision}")
        return Page(items)

    def count(self, *, where=None, between=None, contains=None) -> int:
        """Count all matching records in one read, independent of page size."""
        with self._matching(where, between, contains) as matches:
            return sum(1 for _ in matches)

    def export_json(
        self,
        destination: str | Path,
        *,
        columns: list[str] | tuple[str, ...],
        where=None,
        between=None,
        contains=None,
    ) -> int:
        """Write selected public fields to a new JSON file, returning the row count.

        Read one snapshot in insertion order, oldest first. The caller chooses
        the authorized rows and reviews the content before sharing.
        """
        if type(columns) not in (list, tuple) or not columns:
            raise ValueError("Choose a nonempty list of columns to export.")
        selected = tuple(columns)
        for key in selected:
            if (
                type(key) is not str
                or key not in self._fields
                or key in self._embedded
                or key.startswith("_")
                or _hide_default(key)
            ):
                raise ValueError("Choose public, nonsensitive fields to export.")
        if len(set(selected)) != len(selected):
            raise ValueError("Choose each column only once.")
        _outside_batch()
        target = Path(destination).absolute()
        if target.resolve() == self._database._path:
            raise ValueError("Choose an export path separate from the database.")
        count = 0
        with (
            _private_copy(target) as temp,
            self._matching(where, between, contains, oldest_first=True) as matches,
            temp.open("w", encoding="utf-8", newline="\n") as output,
        ):
            output.write("[")
            for _, _, data in matches:
                output.write(",\n" if count else "\n")
                json.dump(
                    {key: self._wire(key, data[key]) for key in selected},
                    output,
                    allow_nan=False,
                )
                count += 1
            output.write("\n]\n")
        return count

    def sum(
        self, field: str, *, where=None, between=None, contains=None
    ) -> int | float:
        """Total a numeric field over all matches, skipping None and starting at zero."""
        kind = self._fields.get(field)
        if kind not in (int, float):
            raise ValueError("Choose an int or float field to sum.")
        with self._matching(where, between, contains) as matches:
            values = (row[field] for _, _, row in matches if row[field] is not None)
            return math.fsum(values) if kind is float else sum(values)

    @contextmanager
    def _matching(
        self,
        where,
        between,
        contains,
        boundary=None,
        oldest_first=False,
        count=-1,
        *,
        after=None,
        ids=None,
    ):
        where = {} if where is None else dict(where)
        between = {} if between is None else dict(between)
        contains = {} if contains is None else dict(contains)
        if not self._embedded.keys().isdisjoint(
            where
        ) or not self._embedded.keys().isdisjoint(between):
            raise ValueError("Choose scalar fields for filters.")
        for key, part in contains.items():
            if self._fields.get(key) is not str or type(part) is not str:
                raise ValueError(
                    "Use a declared text field and a text substring for contains."
                )
            contains[key] = part.casefold()
        for key, value in where.items():
            self._validate_field(key, value)
            where[key] = _comparable(value)
        for key, (start, stop) in between.items():
            if key in self._enums:
                raise ValueError("Use where with an Enum member instead of a range.")
            self._validate_field(key, start)
            self._validate_field(key, stop)
            start, stop = between[key] = (_comparable(start), _comparable(stop))
            if start is None or stop is None or start >= stop:
                raise ValueError("Choose a range with a start before its end.")

        def matches(rows):
            decode = None
            for identifier, revision, payload in rows:
                # Share one parser per nonempty read, never across concurrent reads.
                if decode is None:
                    decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
                data = self._values(payload, decode)
                if any(_comparable(data[k]) != v for k, v in where.items()):
                    continue
                if any(
                    data[k] is None or not lo <= _comparable(data[k]) < hi
                    for k, (lo, hi) in between.items()
                ):
                    continue
                if any(
                    data[k] is None or part not in data[k].casefold()
                    for k, part in contains.items()
                ):
                    continue
                yield _positive(identifier), _positive(revision), data

        if ids == ():
            yield iter(())
            return
        with self._database._transaction() as db:
            rows = self._database._rows(
                db,
                self._name,
                self._schema,
                boundary,
                oldest_first,
                -1 if where or between or contains else count,
                ids=ids,
            )
            if after is None:
                yield matches(rows)
                return
            from operator import gt, lt

            (identifier, expected), key, ascending = after
            try:
                revision, payload = self._database._lookup(
                    db, self._name, self._schema, identifier
                )
            except Conflict:
                raise ValueError(_BAD_CURSOR) from None
            first = next(matches([(identifier, revision, payload)]), None)
            if first is None or revision != expected:
                raise ValueError(_BAD_CURSOR)
            boundary_key = key(first)
            later = gt if ascending else lt
            yield (row for row in matches(rows) if later(key(row), boundary_key))


def _task():
    # Avoid paying for asyncio on ordinary script startup.
    if "asyncio" not in sys.modules:
        return None
    try:
        return sys.modules["asyncio"].current_task()
    except RuntimeError:
        return None


class _Batch:
    """Join collection operations from one synchronous owner only."""

    def __init__(self, store, connection):
        self.store = store
        self.connection = connection
        self.thread = get_ident()
        self.task = _task()
        self.busy = False

    @contextmanager
    def operation(self, store):
        db = self.connection
        if db is None or self.thread != get_ident() or self.task is not _task():
            raise RuntimeError("Use the transaction only in the task that opened it.")
        if self.store is not store:
            raise RuntimeError("Bind all participating collections to the same store.")
        if self.busy:
            raise RuntimeError("Do not call the store from a transition check.")
        if not db.in_transaction:
            raise RuntimeError("The transaction has already rolled back.")
        self.busy = True
        try:
            # A transition check can reject after UPDATE. Restore that operation
            # even if the application catches the error inside the transaction.
            db.execute("SAVEPOINT hug_operation")
            try:
                yield db
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK TO hug_operation")
                raise
            finally:
                if db.in_transaction:
                    db.execute("RELEASE hug_operation")
        finally:
            self.busy = False


_batch: ContextVar[_Batch | None] = ContextVar("hug_store_batch", default=None)


def _outside_batch():
    if _batch.get() is not None:
        raise RuntimeError(
            "Run migrations, exports, verification and backups outside a transaction."
        )


class _SQLite:
    def __init__(self, path=None):
        self._path = path
        if path is None:
            self._lock = RLock()
            self._memory = None
        elif "HUG_INTERNAL_PORT" in os.environ:
            print(f"hug: SQLite database {self._path}", file=sys.stderr)

    def collection(
        self,
        name: str,
        record: type[_T],
        *,
        check_update: Callable[[_T, _T], None] | None = None,
        reference_owner: str | None = None,
    ) -> _Collection[_T]:
        """Bind a dataclass without I/O. A transition check raises to abort an update.

        For scoped Reference fields set reference_owner to the non-null field
        storing the trusted owner. The store checks equality, not authorization.
        """
        return _Collection(self, name, record, check_update, reference_owner)

    @contextmanager
    def transaction(self):
        """Commit related collection changes together or roll back on an exception.

        Use one store instance, keep the block synchronous and short, and
        handle failures outside it for all-or-nothing behavior. A caught
        operation failure undoes just that operation. External effects cannot
        be undone. This explicit write scope may create the database file.
        """
        if _batch.get() is not None:
            raise RuntimeError("Use one outer store transaction.")
        with self._transaction(write=True, create=True) as db:
            batch = _Batch(self, db)
            token = _batch.set(batch)
            try:
                yield
                if not db.in_transaction:
                    raise RuntimeError("The transaction has already rolled back.")
            finally:
                batch.connection = None
                _batch.reset(token)

    @contextmanager
    def _transaction(self, *, write=False, create=False):
        import sqlite3

        if batch := _batch.get():
            with batch.operation(self) as db:
                yield db
            return
        statement = "BEGIN IMMEDIATE" if write else "BEGIN"
        if self._path is None:
            # Same transaction contract for isolated tests, no filesystem.
            with self._lock:
                if self._memory is None:
                    self._memory = sqlite3.connect(":memory:", check_same_thread=False)
                    finalize(self, self._memory.close)
                if self._memory.in_transaction:
                    raise RuntimeError("Do not call the store from a transition check.")
                with self._memory as db:
                    db.execute(statement)
                    yield db
            return
        if not create and not self._path.exists():
            yield None
            return
        if not write:
            # Acquire the read snapshot before handing control to the caller.
            # A crashed writer may have spilled uncommitted pages to disk.
            # SQLite needs a writable handle to undo those pages. Never
            # replay caller code or convert the caller's read into a write.
            uri = self._path.as_uri()
            with closing(sqlite3.connect(uri + "?mode=ro", uri=True)) as db, db:
                db.execute("BEGIN")
                try:
                    db.execute("PRAGMA schema_version").fetchone()
                except sqlite3.OperationalError as error:
                    if (
                        getattr(error, "sqlite_errorcode", None)
                        != sqlite3.SQLITE_READONLY_ROLLBACK
                    ):
                        raise
                else:
                    yield db
                    return
            with closing(sqlite3.connect(uri + "?mode=rw", uri=True)) as recovery:
                recovery.execute("PRAGMA schema_version").fetchone()
        # Only an explicit add may create a file. Keep the native path
        # for appends, including installed transaction instrumentation.
        if create:
            connection = sqlite3.connect(self._path)
        else:
            mode = "rw" if write else "ro"
            connection = sqlite3.connect(
                self._path.as_uri() + "?mode=" + mode, uri=True
            )
        with closing(connection) as db, db:
            db.execute(statement)
            yield db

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
        if row and schema is not None and row[0] != schema:
            raise ValueError(_SCHEMA_ERROR)
        if (
            not row
            and connection.execute(
                "SELECT 1 FROM hug_records WHERE collection=? LIMIT 1", (name,)
            ).fetchone()
        ):
            raise ValueError(_INCOMPLETE)
        return row

    @staticmethod
    def _columns(db):
        return {row[1] for row in db.execute("PRAGMA table_info(hug_records)")}

    def _revision(self, db):
        # Read original append-only files without migrating them on reads.
        return "revision" if "revision" in self._columns(db) else "1"

    def _lookup(self, db, name, schema, identifier):
        if (
            db is None
            or not self._initialized(db)
            or not self._schema(db, name, schema)
        ):
            raise Conflict(_CONFLICT)
        row = db.execute(
            f"SELECT {self._revision(db)}, payload FROM hug_records WHERE collection=? AND id=?",
            (name, identifier),
        ).fetchone()
        if row is None:
            raise Conflict(_CONFLICT)
        return _positive(row[0]), row[1]

    @contextmanager
    def _edit(self, name, schema, identifier, revision):
        _positive(identifier)
        _positive(revision)
        with self._transaction(write=True) as db:
            current, payload = self._lookup(db, name, schema, identifier)
            if current != revision:
                raise Conflict(_CONFLICT)
            if self._revision(db) == "1":
                db.execute(
                    "ALTER TABLE hug_records ADD COLUMN revision INTEGER NOT NULL DEFAULT 1"
                )
            yield db, payload

    def _add(self, name, schema, payload, operation, check):
        with self._transaction(write=True, create=True) as db:
            if not self._initialized(db):
                db.execute(
                    "CREATE TABLE hug_collections (name TEXT PRIMARY KEY, definition TEXT NOT NULL)"
                )
                db.execute(
                    "CREATE TABLE hug_records (id INTEGER PRIMARY KEY, collection TEXT NOT NULL, payload TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1)"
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
            if operation is not None:
                # The receipt lives on the record itself, even after deleting
                # its payload. Preserve the original collection scope in the key.
                if "operation" not in self._columns(db):
                    db.execute("ALTER TABLE hug_records ADD COLUMN operation TEXT")
                db.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS hug_operation ON hug_records(operation) "
                    "WHERE operation IS NOT NULL"
                )
                key = json.dumps([name, operation])
                previous = db.execute(
                    "SELECT id FROM hug_records WHERE operation=?", (key,)
                ).fetchone()
                if previous:
                    revision, saved = self._lookup(db, name, schema, previous[0])
                    if revision != 1 or saved != payload:
                        raise Conflict(_CONFLICT)
                    return previous[0]
            check(db, payload)
            if operation is None:
                row = db.execute(
                    "INSERT INTO hug_records (collection, payload) VALUES (?, ?)",
                    (name, payload),
                )
            else:
                row = db.execute(
                    "INSERT INTO hug_records (collection, payload, operation) VALUES (?, ?, ?)",
                    (name, payload, key),
                )
            # SQLite triggers can silently ignore an insert and leave a stale ID.
            if row.rowcount != 1 or not row.lastrowid:
                raise ValueError("SQLite did not insert the record.")
        return row.lastrowid

    def _rows(self, db, name, schema, boundary, oldest_first, count, *, ids=None):
        if (
            db is None
            or not self._initialized(db)
            or not self._schema(db, name, schema)
        ):
            if boundary is not None:
                raise ValueError(_BAD_CURSOR)
            return []
        if ids is not None:
            slots = ",".join("?" for _ in ids)
            return db.execute(
                f"SELECT id, {self._revision(db)}, payload FROM hug_records "
                f"WHERE collection=? AND id IN ({slots})",
                (name, *ids),
            )
        if boundary is not None:
            found = db.execute(
                "SELECT 1 FROM hug_records WHERE collection=? AND id=?",
                (name, boundary),
            ).fetchone()
            if not found:
                raise ValueError(_BAD_CURSOR)
        if oldest_first:
            order, comparison, end = "ASC", ">", boundary or 0
        else:
            order, comparison, end = "DESC", "<=", (boundary or 2**63) - 1
        return db.execute(
            f"SELECT id, {self._revision(db)}, payload FROM hug_records "
            f"WHERE collection=? AND id {comparison} ? ORDER BY id {order} LIMIT ?",
            (name, end, count),
        )

    @staticmethod
    @contextmanager
    def _verification(collections):
        import sqlite3

        if collections is None:
            yield None
            return
        if type(collections) not in (tuple, list) or not collections:
            raise ValueError("Supply the matching collection declarations to verify.")
        declarations = {}
        for collection in collections:
            if type(collection) is not _Collection or collection._name in declarations:
                raise ValueError("Supply each collection declaration exactly once.")
            declarations[collection._name] = collection
        try:
            yield declarations
        except sqlite3.DatabaseError:
            # SQLite errors may contain the damaged bytes of private columns.
            raise ValueError(
                "Could not verify the SQLite copy. Check file access and integrity before switching."
            ) from None

    def _verify(self, db, declarations):
        if db is None or not self._initialized(db):
            raise ValueError("Choose an existing hug database to verify.")
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise ValueError("SQLite integrity check failed. Keep the original intact.")

        definitions = db.execute(
            "SELECT name, definition FROM hug_collections"
        ).fetchall()
        if (
            len(definitions) != len(declarations)
            or {name for name, _ in definitions} != declarations.keys()
        ):
            raise ValueError(
                "Verify all stored collections together using the matching code."
            )
        if any(declarations[name]._schema != schema for name, schema in definitions):
            raise ValueError(
                "Stored schema differs. Verify with the matching code before migrating a copy."
            )

        counts = dict.fromkeys(declarations, 0)
        decode = json.JSONDecoder(object_pairs_hook=_unique_fields).decode
        operation = "NULL"
        if "operation" in self._columns(db):
            operation = "operation"
            if db.execute(
                "SELECT 1 FROM hug_records WHERE operation IS NOT NULL "
                "GROUP BY operation HAVING count(*) > 1 LIMIT 1"
            ).fetchone():
                raise ValueError("Duplicate stored operation receipt.")
        # Old append-only databases have no revision column. Preserve their
        # initial revision rather than upgrading them as part of a read.
        rows = db.execute(
            f"SELECT id, {self._revision(db)}, collection, payload, {operation} FROM hug_records"
        )
        with closing(rows):
            for identifier, revision, name, payload, receipt in rows:
                _positive(identifier)
                _positive(revision)
                if receipt is not None:
                    _check_receipt(receipt, name, declarations)
                if name == "" and payload == "":
                    continue  # Reserved ID after deletion, possibly with a receipt.
                if name not in declarations:
                    raise ValueError(_INCOMPLETE)
                collection = declarations[name]
                data = collection._values(payload, decode)
                try:
                    # Historical links to archived choices are valid. Recheck the
                    # target and owner against this snapshot, not the app's database.
                    collection._check_links(db, data, data)
                except Conflict:
                    raise ValueError(
                        "Stored reference or owner no longer matches."
                    ) from None
                counts[name] += 1
        return counts

    def verify(self, *collections: _Collection) -> dict[str, int]:
        """Read one snapshot against all stored declarations, returning live row counts.

        Check storage and links without running constructors or application
        rules. Declarations may come from a different instance of the app.
        """
        _outside_batch()
        with self._verification(collections) as declarations, self._transaction() as db:
            return self._verify(db, declarations)

    def backup(
        self,
        destination: str | Path,
        *,
        verify: tuple[_Collection, ...] | list[_Collection] | None = None,
    ) -> Path:
        """Create a private SQLite backup at a new path. Never overwrite an existing file.

        With verify=(projects, sessions), also check the staged copy against
        those declarations before publishing it.
        """
        import sqlite3

        _outside_batch()
        target = Path(destination).absolute()
        with (
            self._verification(verify) as declarations,
            _private_copy(target) as temp,
            self._transaction() as source,
        ):
            if source is None or not self._initialized(source):
                raise ValueError("Add a record before creating a backup.")
            with closing(sqlite3.connect(temp)) as copy:
                source.backup(copy)
                # Make the new file standalone even if the source uses WAL.
                # Changing the original's journal mode would disrupt clients.
                if copy.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise ValueError("Could not prepare a standalone SQLite copy.")
                if declarations is not None:
                    self._verify(copy, declarations)
                elif copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("SQLite backup failed its integrity check.")
        return target


def memory() -> _SQLite:
    """Create an isolated SQLite database in memory."""
    return _SQLite()


def sqlite(path: str | Path) -> _SQLite:
    """Use a local SQLite file, opened lazily relative to the working directory.

    Bind a dataclass to a collection, add snapshots and read newest first.

        posts = hug.store.sqlite("board.sqlite3").collection("posts", Post)
        identifier = posts.add(Post(...))
        page = posts.recent(cursor=None, limit=20)
        saved = posts.get(identifier)
        posts.update(saved.id, saved.revision, text="Correction")

    Use with db.transaction() for related writes on the same store.
    Private fields are stored too. Choose public columns explicitly in
    hug.table and check permissions in the application's reader and writer.
    """
    return _SQLite(Path(path).resolve())
