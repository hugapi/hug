"""Run each case against SQLite and an in-process emulated DynamoDB."""

import runpy
import tempfile
import unittest
from contextlib import chdir
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import hug
from hug import store, sync

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "linked_journal"
RUN = runpy.run_path(str(EXAMPLE / "rehearse.py"))
NOW = datetime(2026, 1, 1, tzinfo=UTC)


class Related:
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(self.root))
        self.module = runpy.run_path(str(EXAMPLE / "file.py"))
        self.provider = self.backend()
        self.a, self.p, self.e = (
            self.module[k] for k in ("Activity", "Person", "Event")
        )
        self.configure(self.module["model"])

    def configure(self, model):
        self.model = model
        self.group = "journal" if model is self.module["model"] else "associations"
        self.server = self.provider.collection(self.group, model)
        self.server.set_members("kiln", ["ari", "sky"])
        self.ari = self.device("ari")
        self.sky = self.device("sky")

    def device(self, name, household="kiln"):
        return sync.replica(
            name + ".db", self.group, self.model, household=household, subject=name
        )

    def test_reopen_retry_and_rename_first(self):
        RUN["exercise"](self.root, self.provider, ("ari", "sky"), self.module)

    def test_reopen_retry_and_rename_reversed(self):
        RUN["exercise"](self.root, self.provider, ("sky", "ari"), self.module)

    def test_rejected_parent_never_rebinds_to_collision(self):
        with patch("hug._linked.randbelow", return_value=6):
            key = self.ari.add(self.a("Glaze"))
            self.sky.add(self.a("Glaze"))
        person = self.ari.add(self.p("Artist"))
        self.ari.add(self.e(key, person, NOW, "keep draft"))
        self.sky.sync(self.server.connect("sky"))
        receipt = self.ari.sync(self.server.connect("ari"))
        self.assertEqual(
            [o["state"] for o in receipt.values()], ["failed", "confirmed", "failed"]
        )
        self.assertEqual(self.device("ari").operations(), receipt)
        self.assertEqual(self.ari.collection(self.e).snapshots().items, ())
        self.sky.sync(self.server.connect("sky"))
        self.assertEqual(self.sky.collection(self.e).snapshots().items, ())

    def test_stale_archive_and_historical_link(self):
        key = self.ari.add(self.a("Paint"))
        person = self.ari.add(self.p("Kim"))
        entry = self.ari.add(self.e(key, person, NOW))
        self.ari.sync(self.server.connect("ari"))
        self.sky.sync(self.server.connect("sky"))
        self.sky.add(self.e(key, person, NOW))
        self.ari.collection(self.a).update(key, 1, archived=True)
        with self.assertRaises(store.Conflict):
            self.ari.collection(self.a).update(key, 2, title="Speculative")
        self.ari.sync(self.server.connect("ari"))
        result = self.sky.sync(self.server.connect("sky"))
        self.assertEqual(next(iter(result.values()))["state"], "failed")
        self.sky.collection(self.e).update(entry, 1, note="historical")
        self.sky.sync(self.server.connect("sky"))
        self.assertEqual(self.sky.collection(self.e).get(entry).revision, 2)
        for bad in [key, person, 1]:
            with self.assertRaises(store.Conflict):
                self.sky.add(self.e(bad, person, NOW))

    def test_picker_and_scoped_batch(self):
        a = self.ari.add(self.a("Same"))
        b = self.ari.add(self.a("Same"))
        view = self.ari.collection(self.a)
        ref = hug.Reference(view, label="title", archived="archived")
        self.assertEqual({int(x["id"]) for x in ref.search("same").items}, {a, b})
        self.assertEqual(list(view.get_many([b, a, b])), [b, a])
        self.assertEqual(ref.resolve(a).record.title, "Same")
        with self.assertRaises(store.Conflict):
            view.get_many([a, min({1, 2, 3} - {a, b})])
        self.assertEqual(self.sky.collection(self.a).snapshots().items, ())

    def test_authority_rechecks_missing_target(self):
        a = self.ari.add(self.a("Wheel"))
        p = self.ari.add(self.p("Kim"))
        self.ari.add(self.e(a, p, NOW))

        def missing(request):
            op = request.get("operation", {})
            if op.get("table") == "events":
                op["values"]["activity"] = min({1, 2, 3} - {a, p})
            return self.server.connect("ari")(request)

        receipts = self.ari.sync(missing)
        self.assertEqual(
            [r["state"] for r in receipts.values()],
            ["confirmed", "confirmed", "failed"],
        )
        self.sky.sync(self.server.connect("sky"))
        self.assertEqual(self.sky.collection(self.e).snapshots().items, ())

    def test_denied_pull_write_and_receipt_replay(self):
        self.ari.add(self.a("Clay"))
        requests = []
        send = self.server.connect("ari")

        def remember(request):
            requests.append(request)
            return send(request)

        self.ari.sync(remember)
        self.assertEqual(send(requests[0])["state"], "confirmed")
        self.server.set_members("kiln", ["sky"])
        with self.assertRaises(PermissionError):
            send(requests[0])
        with self.assertRaises(PermissionError):
            self.ari.sync(self.server.connect("ari"))
        self.server.set_members("other", ["ari"])
        other = self.device("sky", "other")
        with self.assertRaises(PermissionError):
            other.sync(self.server.connect("sky"))
        other.add(self.a("Private"))
        with self.assertRaises(PermissionError):
            other.sync(self.server.connect("sky"))
        self.assertEqual(next(iter(other.operations().values()))["state"], "pending")
        self.assertEqual(
            self.device("ari", "other").collection(self.a).snapshots().items, ()
        )

    def test_parallel_pair_uniqueness(self):
        m = self.module
        self.configure(
            sync.model(
                m["activities"],
                m["people"],
                m["events"],
                unique={self.e: [("activity", "person")]},
            )
        )
        a = self.ari.add(self.a("Carve"))
        p = self.ari.add(self.p("Kim"))
        self.ari.sync(self.server.connect("ari"))
        self.sky.sync(self.server.connect("sky"))
        for device in (self.ari, self.sky):
            device.add(self.e(a, p, NOW))
        self.ari.sync(self.server.connect("ari"))
        self.sky.sync(self.server.connect("sky"))
        self.assertEqual(next(iter(self.sky.operations().values()))["state"], "failed")
        self.assertEqual(len(self.sky.collection(self.e).snapshots().items), 1)

    def test_optional_unique_reference(self):
        m = self.module
        activity_id = m["ActivityID"]

        @dataclass
        class Detail:
            parent: activity_id | None = None

        detail = m["db"].collection("detail", Detail)
        self.configure(
            sync.model(m["activities"], detail, unique={Detail: [("parent",)]})
        )
        a = self.ari.add(self.a("Plan"))
        self.ari.add(Detail())
        self.ari.add(Detail())
        self.ari.add(Detail(a))
        with self.assertRaises(store.Conflict):
            self.ari.add(Detail(a))
        self.ari.sync(self.server.connect("ari"))
        self.sky.sync(self.server.connect("sky"))
        self.assertEqual(len(self.sky.collection(Detail).snapshots().items), 3)

    def test_migration_refusal(self):
        m = self.module
        self.ari.add(self.a("Keep"))
        self.ari.sync(self.server.connect("ari"))
        self.model = sync.model(m["activities"])
        with self.assertRaisesRegex(ValueError, "Migrate"):
            self.device("ari").operations()
        with self.assertRaisesRegex(ValueError, "Migrate"):
            self.provider.collection("journal", self.model).set_members("kiln", [])
        self.ari.sync(self.server.connect("ari"))
        self.assertEqual(
            self.ari.collection(self.a).snapshots().items[0].record.title, "Keep"
        )


class SQLite(Related, unittest.TestCase):
    def backend(self):
        return sync.sqlite(self.root / "server.db")


class Dynamo(Related, unittest.TestCase):
    def backend(self):
        try:
            from moto import mock_aws
        except ImportError:
            self.skipTest("Install moto[dynamodb] to run the emulated authority.")
        self.enterContext(mock_aws())
        return RUN["emulated"]()


if __name__ == "__main__":
    unittest.main()
