"""Review public controls, dependencies and rows without invoking handlers."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import test_static_cli

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
MARKER = """from pathlib import Path

Path("imported").touch()
print("PRIVATE")
"""


class DataInspection(unittest.TestCase):
    setUp = test_static_cli.StaticCliTests.setUp
    cli = test_static_cli.StaticCliTests.cli

    def trusted(self, name, *flags, status=0):
        trial = subprocess.run(
            [self.binary, "inspect", "--runtime", "file.py", name, "--data", *flags],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(trial.returncode, status, trial)
        self.assertNotIn("PRIVATE", trial.stdout + trial.stderr)
        self.assertFalse((self.root / "called").exists())
        return trial.stdout if not status else trial.stderr

    def source(self, name="file.py"):
        output = self.cli("inspect", name, "--data", "--json").stdout
        self.assertNotIn("PRIVATE", output)
        report = json.loads(output)
        self.assertEqual(report["evidence"], "source")
        return report["functions"]

    def runtime(self, name):
        report = json.loads(self.trusted(name, "--json"))
        self.assertEqual(report["evidence"], "runtime")
        return report["functions"][0]

    def test_workshop_summaries_without_writes(self):
        self.file.write_text(
            MARKER + (EXAMPLES / "workshop_records/file.py").read_text()
        )
        record, reader = self.source()
        summary = self.cli("inspect", "file.py", "--data").stdout
        self.assertIn("Available when task.minutes > 0", summary)
        self.assertIn("output only (init=False)", self.cli("inspect", "recent").stdout)
        self.assertNotIn("display_rows", self.cli("inspect", "recent", "--json").stdout)
        self.assertEqual(reader["display_rows"]["output_only"], ["created"])
        self.assertEqual(reader["display_rows"]["after"], ["record"])
        self.assertEqual(self.runtime("recent")["display_rows"], reader["display_rows"])
        for facts in (record, self.runtime("record")):
            fields = {item["name"]: item for item in facts["inputs"]}
            self.assertNotIn("task.created", fields)
            self.assertEqual(fields["task.station"]["choices"], ["Bench", "Lathe"])
            self.assertEqual(fields["task.minutes"]["duration_unit"], "minutes")
            self.assertEqual(fields["task.minutes"]["bounds"], {"ge": 0})
            self.assertEqual(
                fields["task.remind"]["requirement"],
                {"op": "positive", "field": "task.minutes"},
            )
        self.assertTrue((self.root / "imported").exists())
        self.assertFalse((self.root / "workshop.sqlite3").exists())

    def test_paged_history_is_labeled_separately_from_lists(self):
        self.file.write_text(
            MARKER
            + """from dataclasses import dataclass
import hug

@dataclass
class Task:
    title: str

def record(task: Task): pass
def recent(cursor=None, limit=20) -> hug.Page[Task]: pass
def all_tasks() -> list[Task]: pass
hug.refresh(recent, after=record)
"""
        )
        _, recent, all_tasks = self.source()
        self.assertEqual(all_tasks["result"], "list[Task]")
        self.assertEqual(recent["result"], "hug.Page[Task]")
        self.assertEqual(recent["display_rows"]["page_size"], 20)
        self.assertEqual([f["name"] for f in recent["inputs"]], ["cursor", "limit"])
        for args in [("recent",), ("recent", "--data"), ("file.py", "--data")]:
            output = self.cli("inspect", *args).stdout
            self.assertIn("Display rows from hug.Page[Task]", output)
            if args[0] == "recent":
                self.assertNotIn("list[Task]", output)
        self.assertFalse((self.root / "imported").exists())

    def test_repeated_items_and_conditions(self):
        self.file.write_text(
            (EXAMPLES / "workshop_rules/file.py").read_text()
            + """
def submit(jobs: list[Job]) -> int:
    raise ValueError("PRIVATE")
"""
        )
        self.assertIn("jobs[].handoff", self.cli("inspect", "submit").stdout)
        for facts in (self.source("submit")[0], self.runtime("submit")):
            fields = {f["name"]: f for f in facts["inputs"][0]["items"]}
            self.assertEqual(
                fields["finished"]["requirement"],
                {"op": "not_before", "field": "started"},
            )
            self.assertEqual(
                fields["handoff"]["requirement"],
                {"op": "equals", "equals": "Done", "field": "status"},
            )
        self.assertIn('required when job.status equals "Done"', self.trusted("save"))

    def test_selection_unknown_type_and_unsupported(self):
        self.file.write_text(
            MARKER
            + """
def greeting(name):return name
def unsupported(value: dict): return value
def _hidden(value: str): return value
"""
        )
        self.assertIsNone(self.source()[0]["inputs"][0]["kind"])
        self.assertNotIn("unresolved", self.cli("inspect", "greeting").stdout)
        self.assertEqual(
            self.cli("inspect", "unsupported", "--data").stdout.count(
                "Control unresolved"
            ),
            1,
        )
        self.assertIn("public function", self.trusted("_hidden", status=2))
        self.assertFalse((self.root / "imported").exists())
        for facts in (self.source("greeting")[0], self.runtime("greeting")):
            self.assertTrue(facts["inputs"][0]["selected_text"])
        self.assertIn("hug check", self.trusted("unsupported", status=1))

    def test_trusted_alias_and_registered_selection_never_execute_rules(self):
        self.file.write_text(
            MARKER
            + """
import hug
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

def _sentinel(*args):
    Path("called").touch()
    raise ValueError("PRIVATE")

@dataclass
class Row:
    name:str
    _private:str="PRIVATE"
    added:datetime=field(default_factory=_sentinel,init=False)

def _check(result):
    return _sentinel()

def _provider(request):
    return _sentinel()

@hug.post("/one",include=["name"],provide={"_actor":_provider})
@hug.ensure(_check)
def save(row:Row, *, _actor)->Row:
    _sentinel()

def recent()->list[Row]:
    _sentinel()
"""
        )
        self.assertEqual(
            self.runtime("recent")["display_rows"]["output_only"], ["added"]
        )
        info = self.runtime("save")
        self.assertEqual(info["providers"], 1)
        self.assertEqual(info["output_fields"], [{"name": "name", "type": "str"}])
        self.assertEqual(info["postconditions"], [["result"]])

    def test_private_context_and_references_are_described_without_lookups(self):
        self.file.write_text((EXAMPLES / "workshop_team/app.py").read_text())
        start = self.source("start")[0]
        self.assertTrue(start["private_inputs_required"])
        self.assertTrue(start["inputs"][0]["reference"])
        live = self.runtime("start")
        self.assertTrue(live["private_inputs_required"])
        self.assertTrue(live["inputs"][0]["reference"])
        self.assertNotIn("_actor", json.dumps(live))
        self.assertIn('required when status equals "Done"', self.trusted("revise"))
        self.assertFalse((self.root / "workshop.sqlite3").exists())

    def test_refresh_check_reports_stale_writer_without_private_expression(self):
        source = (EXAMPLES / "workshop_records/file.py").read_text()
        self.file.write_text(MARKER + source.replace("after=record", "after=_PRIVATE"))
        self.assertEqual(self.source()[1]["display_rows"]["after"], [])
        result = self.cli("check", "file.py", "--strict", status=1)
        self.assertIn("HUG-REFRESH-001", result.stderr)
        self.assertNotIn("_PRIVATE", result.stderr)

    def test_flags_and_completions(self):
        self.file.write_text(MARKER + "def write(name:str): return name\n")
        self.assertIn("--data", self.cli("inspect", "--help").stdout)
        for args in (("file.py",), ("write",), ("--runtime", "file.py", "write")):
            self.assertEqual(
                self.cli("completion", "--", "inspect", *args, "--da").stdout.strip(),
                "--data",
            )
        for args in (
            ("--runtime", "file.py"),
            ("--runtime", "file.py", "write", "--openapi"),
            (".",),
            ("write", "--examples"),
            ("file.py", "--layout"),
        ):
            self.cli("inspect", *args, "--data", status=2)
