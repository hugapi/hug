"""Shared storage invariant, tested on disk and under conditional writes."""

import runpy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier
from typing import Annotated
from unittest.mock import patch

import hug
from hug import store, sync

Folded = Annotated[str, hug.Unique(case_sensitive=False)]


@dataclass
class Activity:
    name: Folded
    archived: bool = False


@dataclass
class Exact:
    name: Annotated[str, hug.Unique()]


@dataclass
class Original:
    name: str
    archived: bool = False


class Direct(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = store.sqlite(self.root / "store.db")
        self.items = self.db.collection("activities", Activity)

    def test_modes_archive_rename_and_replay(self):
        exact = self.db.collection("exact", Exact)
        for value in ("Reading", "reading", "é", "e\u0301"):
            exact.add(Exact(value))
        with self.assertRaises(hug.InputError):
            exact.add(Exact("Reading"))
        x = self.items
        a = x.add(Activity("Reading"), operation="first")
        self.assertEqual(a, x.add(Activity("Reading"), operation="first"))
        b = x.add(Activity("Writing"))
        x.update(a, 1, name="reading", archived=True)
        for value in ("Reading", "reading"):
            with self.assertRaises(hug.InputError) as failure:
                x.add(Activity(value))
            self.assertEqual(failure.exception.field, "name")
            self.assertNotIn(value, str(failure.exception))
        with self.assertRaises(hug.InputError):
            x.update(b, 1, name="READING")
        self.assertEqual(x.get(b).revision, 1)
        x.update(a, 2, name="Music")
        x.add(Activity("Reading"))
        x.add(Activity(" Reading"))
        for left, right in (("Straße", "STRASSE"), ("É", "e\u0301")):
            x.add(Activity(left))
            with self.assertRaises(hug.InputError):
                x.add(Activity(right))
        for wrong in (Original, Exact):
            with self.assertRaises(ValueError):
                self.db.collection("activities", wrong).snapshots()

    def test_optional_and_declaration(self):
        @dataclass
        class OptionalName:
            name: Folded | None

        x = self.db.collection("nullable", OptionalName)
        for value in (None, None, ""):
            x.add(OptionalName(value))
        with self.assertRaises(hug.InputError):
            x.add(OptionalName(""))
        with self.assertRaises(TypeError):
            hug.Unique(case_sensitive=0)

        @dataclass
        class Bad:
            n: Annotated[int, hug.Unique()]

        with self.assertRaises(TypeError):
            self.db.collection("bad", Bad)

    def test_record_control_address(self):
        from hug import _worker

        def create(activity: Activity):
            return self.items.add(activity)

        invoke, *_ = _worker._handler(
            create,
            _worker.resolved_signature(create),
            "ui",
            None,
            lambda result: result,
            local_form=True,
        )
        invoke(**{"activity.name": "Reading", "activity.archived": False})
        with self.assertRaises(hug.InputError) as e:
            invoke(**{"activity.name": "reading", "activity.archived": False})
        self.assertEqual(e.exception.field, "activity.name")

    def test_two_independent_keys(self):
        @dataclass
        class Badge:
            name: Folded
            code: Annotated[str, hug.Unique()]

        items = self.db.collection("badges", Badge)
        items.add(Badge("Clay", "Red"))
        for proposed, field in (
            (Badge("clay", "Green"), "name"),
            (Badge("Ink", "Red"), "code"),
        ):
            with self.assertRaises(hug.InputError) as e:
                items.add(proposed)
            self.assertEqual(e.exception.field, field)
        items.add(Badge("Ink", "red"))

    def test_concurrent(self):
        gate = Barrier(2)

        def race(value):
            x = store.sqlite(self.root / "store.db").collection("activities", Activity)
            gate.wait(timeout=5)
            try:
                x.add(Activity(value))
                return True
            except hug.InputError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(race, ["Reading", "reading"])), 1)
        self.assertEqual(len(self.items.snapshots().items), 1)

    def test_migration_rescans_and_preserves(self):
        old = self.db.collection("activities", Original)
        a = old.add(Original("Reading"))
        self.assertEqual(self.items.plan_migration(unique="name").records, 1)
        b = old.add(Original("reading"))
        backup = self.root / "backup.db"
        with self.assertRaisesRegex(ValueError, "resolve duplicate"):
            self.items.plan_migration(unique="name")
        with self.assertRaisesRegex(ValueError, "resolve duplicate"):
            self.items.migrate(unique="name", backup=backup)
        self.assertFalse(backup.exists())
        old.update(b, 1, name="Writing")
        self.items.migrate(unique="name", backup=backup)
        self.assertEqual(self.items.get(b).revision, 2)
        self.assertEqual(
            store.sqlite(backup).collection("activities", Original).get(a).record.name,
            "Reading",
        )
        with self.assertRaises(hug.InputError):
            self.items.add(Activity("reading"))


class Authority:
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.provider = self.provider_for_test()

    def initialize(self, model):
        self.model = model
        self.server = self.provider.collection("journal", model)
        self.server.set_members("kiln", ["ari", "sky"])
        self.server.set_members("other", ["jo"])

    def device(self, subject, scope="kiln"):
        return sync.replica(
            self.root / (subject + scope),
            "journal",
            self.model,
            household=scope,
            subject=subject,
        )

    def test_competing_create_and_rename(self):
        self.initialize(Activity)
        a = self.device("ari")
        b = self.device("sky")
        token = a.add(Activity("Reading"))
        b.add(Activity("reading"))
        # Another client commits between the first read and conditional put.
        backend = self.server._backend
        save = backend.save

        def overlap(*args):
            with patch.object(backend, "save", save):
                b.sync(self.server.connect("sky"))
            return save(*args)

        with patch.object(backend, "save", side_effect=overlap):
            a.sync(self.server.connect("ari"))
        self.assertEqual(a.operations()[token]["duplicate"], "name")
        self.assertEqual(len(a.snapshots().items), 1)
        a.update(1, 1, name="Reading")
        a.add(Activity("Writing"))
        a.sync(self.server.connect("ari"))
        refused = a.update(2, 1, name="reading")
        a.sync(self.server.connect("ari"))
        self.assertEqual(a.operations()[refused]["duplicate"], "name")
        self.assertEqual(a.snapshots().items[0].record.name, "Writing")
        jo = self.device("jo", "other")
        jo.add(Activity("Reading"))
        jo.sync(self.server.connect("jo"))
        self.assertEqual(len(jo.snapshots().items), 1)
        unauthorized = self.device("sky", "other")
        request = unauthorized.add(Activity("Reading"))
        with self.assertRaises(PermissionError):
            unauthorized.sync(self.server.connect("sky"))
        self.assertNotIn("duplicate", unauthorized.operations()[request])

    def test_exact(self):
        self.initialize(Exact)
        a = self.device("ari")
        for name in ("Reading", "reading", "Reading"):
            token = a.add(Exact(name))
        a.sync(self.server.connect("ari"))
        self.assertEqual(len(a.snapshots().items), 2)
        self.assertEqual(a.operations()[token]["duplicate"], "name")

    def test_lost_reply_parent_and_child(self):
        db = store.memory()
        items = db.collection("activities", Activity)

        @dataclass
        class Event:
            activity: Annotated[int, hug.Reference(items, label="name")]

        events = db.collection("events", Event)
        self.initialize(sync.model(items, events))
        for user, value in (("ari", "Reading"), ("sky", "reading")):
            local = self.device(user)
            key = local.add(Activity(value))
            local.add(Event(key))

        def lose(request):
            self.server.connect("ari")(request)
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            self.device("ari").sync(lose)
        rejected = list(self.device("sky").sync(self.server.connect("sky")).values())
        self.assertEqual([r["state"] for r in rejected], ["failed", "failed"])
        self.assertEqual(rejected[0]["duplicate"], "name")
        self.assertEqual(rejected[1]["operation"]["values"]["activity"], key)
        for user in ("ari", "sky"):
            local = self.device(user)
            local.sync(self.server.connect(user))
            (event,) = local.collection(Event).snapshots().items
            (winner,) = local.collection(Activity).snapshots().items
            self.assertEqual(event.record.activity, winner.id)
            self.assertNotEqual(event.record.activity, key)


class SQLite(Authority, unittest.TestCase):
    def provider_for_test(self):
        return sync.sqlite(self.root / "server.db")


class Dynamo(Authority, unittest.TestCase):
    def provider_for_test(self):
        try:
            from moto import mock_aws
        except ImportError:
            self.skipTest("Install moto[dynamodb] for emulation.")
        self.enterContext(mock_aws())
        return runpy.run_path(
            str(
                Path(__file__).resolve().parents[1]
                / "examples/linked_journal/rehearse.py"
            )
        )["emulated"]()
