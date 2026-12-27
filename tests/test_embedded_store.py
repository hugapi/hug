"""One durable snapshot for a bounded, ordinary dataclass input."""

import json
import sqlite3
import unittest
from contextlib import closing
from dataclasses import dataclass, field, make_dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from unittest.mock import patch

import hug
from hug import _native, store


@dataclass(frozen=True, slots=True)
class Station:
    title: Annotated[str, hug.Length(min=1)]
    _operator: str
    opened: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))


@dataclass(slots=True)
class Step:
    task: Literal["Cut", "Paint"]
    minutes: Annotated[int, hug.Range(ge=0)]


@dataclass
class Batch:
    title: str
    station: Station
    steps: list[Step] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


def draft():
    return Batch("Lid", Station("Bench", "Jo"), [Step("Cut", 7)], ["oak"])


class EmbeddedStore(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "workshop.sqlite3"
        self.copy = root / "copy.sqlite3"

    def stores(self):
        yield store.memory()
        yield store.sqlite(self.path)

    def test_writes_and_reads_detach_repeated_objects_and_restore_timestamps(self):
        for db in self.stores():
            batches = db.collection("batches", Batch)
            entry = draft()
            started = entry.station.opened
            entry.steps.append(entry.steps[0])
            key = batches.add(entry)
            entry.steps[0].minutes = 8
            entry.tags.clear()
            item = batches.get(key)
            self.assertEqual(item.record.steps, [Step("Cut", 7)] * 2)
            self.assertEqual(item.record.tags, ["oak"])
            item.record.steps[0].minutes = 9
            item.record.tags.append("trim")
            self.assertEqual(item.record.steps[1].minutes, 7)
            self.assertEqual(batches.get(key).record.steps[0].minutes, 7)
            saved = batches.update(key, item.revision, steps=item.record.steps)
            item.record.steps.clear()
            self.assertEqual(saved.record.steps, [Step("Cut", 9), Step("Cut", 7)])
            saved.record.steps.reverse()
            with self.assertRaises(store.Conflict):
                batches.update(key, item.revision, steps=[])
            self.assertEqual(batches.count(), 1)
            with (
                patch.object(Station, "__init__", side_effect=AssertionError),
                patch.object(Step, "__init__", side_effect=AssertionError),
                patch.object(Batch, "__init__", side_effect=AssertionError),
            ):
                latest = batches.snapshots().items[0]
                self.assertEqual(latest.revision, 2)
                self.assertEqual([s.minutes for s in latest.record.steps], [9, 7])
                self.assertEqual(
                    latest.record.station.opened.isoformat(), started.isoformat()
                )
                self.assertEqual(latest.record.station._operator, "Jo")
                self.assertEqual(db.verify(batches), {"batches": 1})
                self.assertEqual(batches.get_many([key])[key], latest)
        db.backup(self.copy, verify=[batches])
        recovered = store.sqlite(self.copy).collection("batches", Batch)
        self.assertEqual(recovered.get(key), latest)
        recovered.delete(key, 2)
        self.assertEqual(recovered.count(), 0)
        self.assertEqual(
            store.sqlite(self.path).collection("batches", Batch).get(key), latest
        )

    def test_nested_rules_check_writes_but_never_reads(self):
        calls = []

        def valid(minutes):
            calls.append(minutes)
            return minutes != 13

        @hug.require(valid, field="minutes", message="Choose another time.")
        @dataclass
        class Timed:
            minutes: Annotated[int, hug.Range(ge=0)]

        @dataclass
        class Record:
            primary: Timed
            tasks: list[Timed]

        for db in self.stores():
            records = db.collection("entries", Record)
            key = records.add(Record(Timed(1), [Timed(2)]))
            self.assertCountEqual(calls, [1, 2])
            calls.clear()
            first = records.get(key)
            self.assertEqual(db.verify(records), {"entries": 1})
            self.assertEqual(records.recent().items[0], first.record)
            self.assertEqual(calls, [])
            for value in (-1, 13):
                with self.assertRaises(hug.InputError) as err:
                    records.update(key, 1, primary=Timed(value))
                self.assertEqual(err.exception.field, "primary.minutes")
                with self.assertRaises(hug.InputError) as err:
                    records.add(Record(Timed(2), [Timed(3), Timed(value)]))
                self.assertEqual(err.exception.field, "tasks")
            self.assertEqual(records.count(), 1)
            self.assertEqual(records.get(key), first)
            calls.clear()

    def test_reject_invalid_and_oversized_parts_before_committing(self):
        for db in self.stores():
            batches = db.collection("batches", Batch)
            key = batches.add(draft())
            good = batches.update(
                key,
                1,
                tags=["oak"] * _native.MAX_ITEMS,
                steps=[Step("Paint", 0)] * _native.MAX_ROWS,
            )
            for changes in (
                {"steps": [Step("Paint", True)]},
                {"steps": [Step("unknown", 1)]},
                {"steps": [{"task": "Cut", "minutes": 4}]},
                {"steps": [Step("Paint", 1)] * (_native.MAX_ROWS + 1)},
                {"tags": ["oak"] * (_native.MAX_ITEMS + 1)},
                {"tags": ["oak", 1]},
                {"tags": "one"},
                {"station": {"title": "Bench"}},
            ):
                with (
                    self.subTest(key=next(iter(changes))),
                    self.assertRaises((ValueError, TypeError)),
                ):
                    batches.update(key, 2, **changes)
            with self.assertRaises(hug.InputError) as err:
                batches.update(key, 2, station=Station("", "Sam"))
            self.assertEqual(err.exception.field, "station.title")
            self.assertEqual(batches.get(key), good)

    def test_compounds_are_not_scalar_columns(self):
        for db in self.stores():
            batches = db.collection("batches", Batch)
            entry = draft()
            key = batches.add(entry)
            for name in ("station", "steps", "tags"):
                with self.subTest(name=name):
                    part = getattr(entry, name)
                    with self.assertRaises(ValueError):
                        batches.snapshots(order_by=name)
                    with self.assertRaises(ValueError):
                        batches.count(where={name: part})
                    with self.assertRaises(ValueError):
                        batches.count(contains={name: "oak"})
                    with self.assertRaises(ValueError):
                        batches.count(between={name: (part, part)})
                    with self.assertRaises(ValueError):
                        batches.get(key).row(name)
                    with self.assertRaises(ValueError):
                        batches.export_json(self.copy, columns=[name])
                    self.assertFalse(self.copy.exists())
            self.assertEqual(batches.count(where={"title": "Lid"}), 1)

    def test_stored_compound_payload_rejects_malformed_shapes_without_disclosure(self):
        db = store.sqlite(self.path)
        batches = db.collection("batches", Batch)
        key = batches.add(draft())
        canary = "private-canary"
        with closing(sqlite3.connect(self.path)) as sql:
            raw = sql.execute("SELECT payload FROM hug_records").fetchone()[0]
            original = json.loads(raw)
            station, step = original["station"], original["steps"][0]
            for bad in (
                {"steps": [{**step, "minutes": True}]},
                {"steps": {"secret": canary}},
                {"steps": [step] * (_native.MAX_ROWS + 1)},
                {"tags": [canary, 5]},
                {"station": {**station, "title": None}},
                {"station": {**station, "opened": "2026-01-01T08:15:00"}},
                {"station": {**station, "private": canary}},
                {"station": {"title": canary}},
            ):
                with sql:
                    sql.execute(
                        "UPDATE hug_records SET payload=?",
                        (json.dumps(original | bad),),
                    )
                for check in (lambda: batches.get(key), lambda: db.verify(batches)):
                    with self.assertRaises(ValueError) as caught:
                        check()
                    self.assertNotIn(canary, str(caught.exception))
            with self.assertRaises(ValueError):
                db.backup(self.copy, verify=[batches])
            self.assertFalse(self.copy.exists())

    def test_shape_change_requires_explicit_conversion_but_nullable_addition_is_safe(
        self,
    ):
        @dataclass
        class Legacy:
            name: str

        @dataclass
        class Expanded(Legacy):
            station: Station | None = None

        @dataclass
        class OtherStation:
            title: str

        @dataclass
        class Changed(Legacy):
            station: OtherStation | None = None

        for db in self.stores():
            key = db.collection("jobs", Legacy).add(Legacy("Door"))
            jobs = db.collection("jobs", Expanded)
            plan = jobs.plan_migration()
            self.assertEqual(plan, store.Migration(("station",), 1))
            self.assertEqual(
                jobs.migrate(backup=self.copy if self.path.exists() else None), plan
            )
            self.assertEqual(jobs.get(key).record, Expanded("Door"))
            saved = jobs.update(key, 1, station=Station("Bench", "Sam"))
            changed = db.collection("jobs", Changed)
            with self.assertRaises(ValueError):
                changed.plan_migration()
            with self.assertRaises(ValueError):
                changed.get(key)
            self.assertEqual(jobs.get(key), saved)

    def test_nested_transition_mutation_rolls_back_without_mutating_the_draft(self):
        def change(before, after):
            after.steps[0].minutes = 10
            after.tags.clear()

        for db in self.stores():
            records = db.collection("batches", Batch, check_update=change)
            key = records.add(draft())
            original = records.get(key)
            steps = [Step("Paint", 8)]
            tags = ["cedar"]
            with self.assertRaisesRegex(ValueError, "must not change"):
                records.update(key, 1, steps=steps, tags=tags)
            self.assertEqual(records.get(key), original)
            self.assertEqual(steps, [Step("Paint", 8)])
            self.assertEqual(tags, ["cedar"])

    def test_nested_predicates_require_migration_consent(self):
        calls = []

        def valid(minutes):
            calls.append(minutes)
            return minutes > 0

        @hug.require(valid, field="minutes", message="Check time.")
        @dataclass
        class Checked:
            minutes: int

        @dataclass
        class Legacy:
            timing: Checked

        @dataclass
        class Current(Legacy):
            note: str = ""

        for db in self.stores():
            key = db.collection("tasks", Legacy).add(Legacy(Checked(10)))
            calls.clear()
            jobs = db.collection("tasks", Current)
            plan = jobs.plan_migration()
            backup = self.copy if self.path.exists() else None
            with self.assertRaisesRegex(ValueError, "check_requirements"):
                jobs.migrate(backup=backup)
            self.assertFalse(self.copy.exists())
            self.assertEqual(calls, [])
            self.assertEqual(jobs.migrate(backup=backup, check_requirements=True), plan)
            self.assertEqual(jobs.get(key).record, Current(Checked(10)))
            self.assertEqual(calls, [10])

    def test_unsupported_graphs_refuse_before_opening_storage(self):
        db = store.sqlite(self.path)
        target = db.collection("stations", Station)
        ref = Annotated[int, hug.Reference(target, label="title")]

        @dataclass
        class Related:
            station: ref

        kind = Step
        for i in range(4):
            kind = make_dataclass(f"Layer{i}", [("child", kind)])
        for nested in (Related, list[Related], list[Batch], list[list[str]], kind):
            with self.subTest(kind=nested), self.assertRaises((ValueError, TypeError)):
                db.collection(
                    "unsupported", make_dataclass("Task", [("detail", nested)])
                )
        self.assertFalse(self.path.exists())

    def test_repeated_shared_type_cannot_expand_into_unbounded_schema(self):
        kind = Step
        for level in range(3):
            kind = make_dataclass(f"Layer{level}", [(f"f{i}", kind) for i in range(9)])
        with self.assertRaisesRegex(TypeError, "512 record shapes"):
            store.sqlite(self.path).collection("wide", kind)
        self.assertFalse(self.path.exists())
