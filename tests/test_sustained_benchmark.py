"""Audit the recorded sustained overload controls without spawning a worker."""

import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
VERIFY = runpy.run_path(str(BENCH / "verify_sustained.py"))
ROOT = BENCH / "results"


class Sustained(unittest.TestCase):
    def test_recompute_route_denominators_and_tail(self):
        rows = [
            ["quote", "refusal", 7, 11],
            ["asset", "ok", 8, 12],
            ["write", "refusal", 9, 13],
        ]
        counts = {
            name: {
                "offered": 1,
                "outcomes": {outcome: 1},
                "latency_ns": {"max": elapsed},
            }
            for name, outcome, _, elapsed in rows
        }
        routes = VERIFY["routes"]
        routes(rows, counts, 3)
        for wrong in (
            ["write", "ok", 9, 13],
            ["write", "refusal", 9, 14],
            ["write", "client_drop", None, None],
        ):
            with self.assertRaises(ValueError):
                routes([*rows[:2], wrong], counts, 3)
        with self.assertRaises(ValueError):
            routes(rows, counts, 6)

    def test_held_write_is_not_a_queue_expiration(self):
        records = []
        for route in ("/quote", "/write", "/audit"):
            calls = {"/quote": 2, "/write": 16, "/audit": 4}[route]
            refused = int(route != "/audit")
            requests = calls + refused
            for n in [1, 2, 4, 8, 16, requests]:
                if n > requests or (records and n == records[-1]["requests"]):
                    continue
                records.append(
                    {
                        "version": 1,
                        "method": "POST" if route == "/write" else "GET",
                        "route": route,
                        "requests": n,
                        "refused": refused,
                        "queued": 0,
                        "queue_peak": 1,
                        "active": 0,
                        "peak": min(calls, 16),
                        "abandoned": 0,
                        "deadlines": 0,
                        "queue_cancelled": 0,
                        "unknown_writes": 0,
                        "queue_expired": refused,
                        "stages": {
                            "total": {"n": n, "window": n},
                            "callback": {"n": calls, "window": calls},
                            "queue_wait": {"n": refused, "window": refused},
                        },
                    }
                )
        counters = VERIFY["counters"]
        self.assertEqual(counters(records, 1, 1, 1)["/write"]["callbacks"], 16)
        for changes in (
            {"unknown_writes": 1},
            {"active": 1},
            {"queue_peak": 9},
            {"queue_expired": 2},
            {"queued": 1},
        ):
            mutated = [
                row | changes if row["route"] == "/write" else row for row in records
            ]
            with self.assertRaises(ValueError):
                counters(mutated, 1, 1, 1)
        with self.assertRaises(ValueError):
            counters(records[:-1], 1, 1, 1)

    def test_exact_disk_reopen(self):
        driver = runpy.run_path(str(BENCH / "sustained.py"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "CREATE TABLE hug_records(id INTEGER PRIMARY KEY, collection TEXT, payload TEXT)"
                )
                db.executemany(
                    "INSERT INTO hug_records (collection,payload) VALUES ('writes',?)",
                    [('{"ticket":1}',), ('{"ticket":0}',)],
                )
            self.assertEqual(driver["reopen"](path, 2)["tickets"], [1, 0])
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("""UPDATE hug_records SET payload='{"ticket":0}'""")
            with self.assertRaises(RuntimeError):
                driver["reopen"](path, 2)

    def test_archived_pair(self):
        paths = [
            ROOT / f"linux-sustained-{mode}.json.gz"
            for mode in ("profile", "dev", "disk")
        ]
        if not any(p.exists() for p in paths):
            self.skipTest("Raw measurements are omitted from source distributions")
        reports = [VERIFY["BASE"]["read"](p) for p in paths]
        self.assertEqual(reports[0]["sha256"], reports[1]["sha256"])
        for key in ("wheel", "package_manifest", "helpers", "extension", "binary"):
            self.assertEqual(reports[2]["sha256"][key], reports[1]["sha256"][key])
        self.assertNotEqual(
            reports[2]["sha256"]["fixture"], reports[1]["sha256"]["fixture"]
        )
        for index, report in enumerate(reports):
            self.assertEqual(report["options"].get("disk", False), index == 2)
            self.assertFalse(report["options"]["smoke"])
            self.assertIs(report["options"]["dev"], bool(index))
            summary = VERIFY["verify"](report)
            for trial in summary:
                self.assertEqual(trial["probes"], 9_000 if index else 54_000)
                self.assertEqual(trial["probes"], trial["assets"] + trial["refused"])
            if index == 2:
                tickets = report["trials"][0]["storage"]["tickets"]
                first = tickets[0]
                tickets[0] = tickets[1]
                with self.assertRaisesRegex(ValueError, "SQLite rows"):
                    VERIFY["verify"](report)
                tickets[0] = first
            arm = report["trials"][0]
            arm["quiet"][-1]["grandchildren"].append(999)
            with self.assertRaisesRegex(ValueError, "process tree"):
                VERIFY["verify"](report)
            arm["quiet"][-1]["grandchildren"].clear()
            arm["after_quiet"]["started"].append(-1)
            with self.assertRaisesRegex(ValueError, "started"):
                VERIFY["verify"](report)
