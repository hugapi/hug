"""Exercise automatic paged record history through the local Flutter transport."""

import runpy
import unittest
from contextlib import chdir
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
OPEN = bridge["OPEN"]
READ = {"action": "read", "id": "recent"}
BENCH = {"station": "Bench"}
SOURCE = """from dataclasses import dataclass
from pathlib import Path
from typing import Literal
import hug

@dataclass
class Task:
    title: str
    station: str
    _internal: str = "private-canary"

_tasks = hug.store.sqlite("tasks.db").collection("tasks", Task)

def record(task: Task):
    _tasks.add(task)

def recent(cursor=None, limit=2, *, station: Literal["All","Bench"]="All") -> hug.Page[Task]:
    with Path("calls").open("a") as log:
        print(station, limit, cursor is None, file=log)
    where = None if station == "All" else {"station": station}
    raw = None if cursor is None else cursor.removeprefix("private-canary:")
    page = _tasks.recent(raw, limit, where=where)
    if Path("broken").exists():
        return [Task("private-canary", "Bench")]
    if Path("oversize").exists():
        return hug.Page([Task("private-canary", "Bench")] * (limit + 1))
    token = "private-canary:" + page.next_cursor if page.next_cursor else None
    return hug.Page(page.items, token)
"""
OPT_IN = "hug.refresh(recent, after=record)\n"


class PagedHistory(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.source.write_text(SOURCE + OPT_IN)

    def save(self, title, station="Bench"):
        values = {"task.title": title, "task.station": station}
        reply = self.send({"action": "submit", "id": "record", "values": values})
        self.assertIn("result", reply)

    def test_recent_is_a_filtered_table_with_private_continuations(self):
        self.start(".")
        form, table = self.send(OPEN)["root"]["children"]
        self.assertEqual(table["kind"], "table")
        self.assertEqual(table["refresh"], form["id"])
        self.assertEqual(table["columns"], ["Title", "Station"])
        self.assertEqual([f["name"] for f in table["filters"]], ["station"])
        self.save("Cut")
        self.save("Drill", "Lathe")
        self.save("Sand")
        self.assertFalse(self.calls.exists())
        first = self.send(READ)
        self.assertEqual(first["rows"], [["Sand", "Bench"], ["Drill", "Lathe"]])
        self.assertEqual(set(first), {"rows", "next"})
        older = dict(READ, page=first["next"])
        for request in (
            dict(older, filters=BENCH),
            dict(READ, page="private-canary:2"),
            dict(READ, filters={"station": "unknown"}),
            dict(READ, filters={"limit": 90}),
            dict(READ, cursor="2"),
            {"action": "submit", "id": "recent", "values": {}},
        ):
            self.assertIn("error", self.send(request))
        self.assertEqual(self.calls.read_text().splitlines(), ["All 2 True"])
        self.assertEqual(self.send(older), {"rows": [["Cut", "Bench"]]})
        self.assertEqual(
            self.send(dict(READ, filters=BENCH)),
            {"rows": [["Sand", "Bench"], ["Cut", "Bench"]]},
        )
        self.assertEqual(
            self.calls.read_text().splitlines(),
            ["All 2 True", "All 2 False", "Bench 2 True"],
        )

    def test_evicted_handle_does_not_call_reader(self):
        self.start(".")
        self.send(OPEN)
        for name in ("Cut", "Paint", "Dry"):
            self.save(name)
        handle = self.send(READ)["next"]
        for _ in range(64):
            self.assertIn("next", self.send(READ))
        before = self.calls.read_bytes()
        self.assertIn("error", self.send(dict(READ, page=handle)))
        self.assertEqual(self.calls.read_bytes(), before)

    def test_page_annotation_alone_never_starts_reads(self):
        self.source.write_text(SOURCE)
        self.start(".")
        self.send(OPEN)
        self.save("Cut")
        self.assertIn("error", self.send(READ))
        self.assertFalse(self.calls.exists())

    def test_bad_paging_defaults_rejected_at_registration_without_reading(self):
        with chdir(self.root):
            for parameters in (
                "cursor=None",
                "limit=2",
                "cursor='start', limit=2",
                "cursor=None, limit=True",
                "cursor=None, limit=0",
                "cursor=None, limit=101",
                "cursor=None, limit=2, /",
            ):
                self.source.write_text(
                    SOURCE.replace("cursor=None, limit=2", parameters) + OPT_IN
                )
                with (
                    self.subTest(parameters=parameters),
                    self.assertRaisesRegex(ValueError, "paging"),
                ):
                    runpy.run_path(str(self.source))
                self.assertFalse(self.calls.exists())
                self.assertFalse((self.root / "tasks.db").exists())

    def test_invalid_page_can_retry_read_without_replaying_writer(self):
        self.start(".")
        self.send(OPEN)
        self.save("Cut")
        for fault in ("broken", "oversize"):
            marker = self.root / fault
            marker.touch()
            self.assertIn("error", self.send(READ))
            marker.unlink()
        self.assertEqual(self.send(READ), {"rows": [["Cut", "Bench"]]})
        self.assertEqual(self.calls.read_text().splitlines(), ["All 2 True"] * 3)


if __name__ == "__main__":
    unittest.main()
