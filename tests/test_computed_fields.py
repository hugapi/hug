"""Plain dataclass calculations and explicit data, independent of getters."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hug._projection import ProjectionError, compile_result

import hug
from hug import _worker
from test_runtime import HUG, api_request, server

SOURCE = """from dataclasses import dataclass, field
from pathlib import Path
import hug

Path("imported").touch()

def _positive(pieces):
    with Path("checks").open("a") as stream:
        stream.write("check\\n")
    return pieces > 0

@hug.require(_positive,field="pieces",message="Choose one or more pieces.")
@dataclass(slots=True)
class Batch:
    pieces: int
    unit: int
    total: int = field(init=False)
    description: str = field(init=False)

    def __post_init__(self):
        self.total = self.pieces * self.unit
        self.description = f"Batch total {self.total}"

    @property
    def personal(self):
        Path("getter").touch()
        raise AssertionError("PRIVATE")

_batches: list[Batch]=[]

def record(batch: Batch) -> Batch:
    Path("called").touch()
    _batches.append(batch)
    return batch

def recent() -> list[Batch]:
    return _batches
"""


class Computed(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.module = self.root / "file.py"
        self.module.write_text(SOURCE)

    def cli(self, *args, status=0):
        reply = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(reply.returncode, status, reply)
        self.assertNotIn("PRIVATE", reply.stdout + reply.stderr)
        self.assertFalse((self.root / "getter").exists())
        return reply.stderr if status else reply.stdout

    def test_source_and_runtime_checks_then_computation(self):
        plan = json.loads(self.cli("inspect", "file.py", "--data", "--json"))
        create, read = plan["functions"]
        self.assertEqual(
            [f["name"] for f in create["inputs"]], ["batch.pieces", "batch.unit"]
        )
        self.assertEqual(read["display_rows"]["output_only"], ["total", "description"])
        self.assertNotIn("personal", str(plan))
        self.assertFalse((self.root / "imported").exists())
        self.cli("inspect", "--runtime", "file.py", "record", "--data")
        self.cli("run", "record", "--help")
        args = ("run", "record", "--batch.pieces", "6", "--batch.unit", "7")
        self.cli(*args, "--batch.total", "100", status=2)
        self.assertFalse((self.root / "checks").exists())
        self.assertFalse((self.root / "called").exists())
        self.assertEqual(
            json.loads(self.cli(*args)),
            {"pieces": 6, "unit": 7, "total": 42, "description": "Batch total 42"},
        )
        self.assertEqual((self.root / "checks").read_text(), "check\n")

    def test_declared_int_refuses_bool_after_return(self):
        self.module.write_text(
            SOURCE.replace("self.pieces * self.unit", "self.pieces > self.unit")
        )
        diagnostic = self.cli(
            "run", "record", "--batch.pieces", "6", "--batch.unit", "7", status=1
        )
        self.assertIn("result.total", diagnostic)
        self.assertTrue((self.root / "called").exists())
        self.assertEqual((self.root / "checks").read_text(), "check\n")

    def test_http_output_only_inputs_refused_without_predicate(self):
        with server(self.root, "record", api=True) as host:
            for extra in ("total", "personal"):
                payload = json.dumps({"batch": {"pieces": 6, "unit": 7, extra: 55}})
                self.assertEqual(api_request(host, "/record", payload)[0], 400)
            self.assertFalse((self.root / "checks").exists())
            status, reply = api_request(
                host, "/record", '{"batch":{"pieces":6,"unit":7}}'
            )
            self.assertEqual(status, 200, reply)
            self.assertEqual(json.loads(reply)["total"], 42)
            self.assertFalse((self.root / "getter").exists())

    def test_slots_and_restore_do_not_recompute(self):
        calls = []

        @dataclass(slots=True)
        class Batch:
            pieces: int
            price: int = 5
            total: int = field(init=False)

            def __post_init__(self):
                calls.append("compute")
                self.total = self.pieces * self.price

        db = hug.store.sqlite(self.root / "batches.db")
        batches = db.collection("batches", Batch)
        key = batches.add(Batch(4))
        changed = batches.update(key, 1, pieces=6, total=30)
        self.assertEqual(changed.record.total, 30)
        self.assertEqual(db.collection("batches", Batch).get(key).record.total, 30)
        self.assertEqual(calls, ["compute"])

    def test_descriptor_collision_refused_even_with_dynamic_output(self):
        calls = []

        @dataclass
        class Batch:
            total: Any

        @dataclass
        class Accessor:
            token: str = "PRIVATE"

            def __get__(self, obj, owner):
                calls.append("read")
                return 9

            def __set__(self, obj, value):
                calls.append("write")

        def save(record: Batch):
            calls.append("submit")

        current = Batch(5)
        Batch.total = Accessor()
        with self.assertRaisesRegex(ProjectionError, "descriptor"):
            compile_result(Batch)(current)
        with self.assertRaisesRegex(ProjectionError, "descriptor"):
            _worker._handler(
                save, _worker.resolved_signature(save), "ui", None, lambda v: v
            )
        self.assertEqual(calls, [])

    def test_owner_and_label_never_resolve_through_getters(self):
        calls = []

        @dataclass
        class Item:
            label: str
            owner: str

        db = hug.store.memory()
        items = db.collection("items", Item)
        key = items.add(Item("Brush", "A"))
        lookup = hug.Reference(items, label="label", owner="owner")
        with self.assertRaises(hug.store.Conflict):
            lookup.resolve(key, actor="B")

        def getter(self):
            calls.append("read")
            return "B"

        def setter(self, v):
            calls.append("write")

        Item.owner = property(getter, setter)
        with self.assertRaisesRegex(ProjectionError, "descriptor"):
            db.collection("again", Item)
        for action in (
            lambda: lookup.resolve(key, actor="B"),
            lambda: lookup.search(actor="A"),
            lambda: items.update(key, 1, label="Paint"),
        ):
            with self.assertRaisesRegex(ProjectionError, "descriptor"):
                action()
        del Item.owner
        self.assertEqual(lookup.resolve(key, actor="A").record.label, "Brush")
        self.assertEqual(calls, [])

    def test_reject_slot_aliases_and_private_collisions_before_io(self):
        @dataclass(slots=True)
        class Project:
            title: str
            _private: str

        db = hug.store.sqlite(self.root / "local.db")
        Project.title = Project._private
        with self.assertRaisesRegex(ProjectionError, "aliased slot"):
            db.collection("projects", Project)

        @dataclass
        class Other:
            _member: str

        Other._member = property(lambda self: "PRIVATE")
        with self.assertRaisesRegex(ProjectionError, "descriptor") as bad:
            db.collection("other", Other)
        self.assertNotIn("_member", str(bad.exception))
        self.assertFalse((self.root / "local.db").exists())

    def test_static_fields_ignore_dynamic_attribute_access(self):
        @dataclass(frozen=True)
        class Team:
            label: str = "Brush"
            owner: str = "A"

            def __getattribute__(self, name):
                if name in ("label", "owner"):
                    raise AssertionError("attribute hook ran")
                return super().__getattribute__(name)

        items = hug.store.memory().collection("teams", Team)
        key = items.add(Team())
        lookup = hug.Reference(items, label="label", owner="owner")
        self.assertEqual(lookup.resolve(key, actor="A").id, key)
        self.assertEqual(lookup.search(actor="A").items[0]["label"], "Brush")
        self.assertEqual(items.update(key, 1, label="Paint").revision, 2)
