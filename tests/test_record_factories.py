"""Generated values stay out of inputs. A factory is never a preview value."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from hug import _native, _worker
from test_runtime import HUG, api_request, server

MODULE = """from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

Path("imported").touch()

@dataclass
class Details:
    station: str = "Bench"

@dataclass
class Task:
    title: str
    tags: list[str] = field(default_factory=list)
    details: Details = field(default_factory=Details)
    state: str = field(init=False, default="Ready")
    day: date = field(init=False, default_factory=date.today)
    _count: int = field(init=False, default=7)

def submit(task: Task) -> Task:
    assert task._count == 7
    Path("submitted").touch()
    return task
"""


class Factories(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.folder / "tasks.py"
        self.file.write_text(MODULE)
        self.called = self.folder / "submitted"

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.folder,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=12,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_metadata_and_live_calls(self):
        plan = json.loads(self.cli("inspect", "submit", "--json"))
        fields = plan["fields"]
        self.assertEqual(
            [f["name"] for f in fields],
            ["task.title", "task.tags", "task.details.station"],
        )
        self.assertEqual(fields[1]["control"], "repeatable_text")
        self.assertFalse(fields[1]["required"])
        self.assertEqual(fields[1]["default"], "[]")
        self.assertFalse((self.folder / "imported").exists())
        self.cli(
            "run", "submit", "--task.title", "Book", "--task.state", "Skip", status=2
        )
        self.assertFalse(self.called.exists())
        today = date.today()
        first = json.loads(self.cli("run", "submit", "--task.title", "Book"))
        self.assertIn(date.fromisoformat(first.pop("day")), (today, date.today()))
        self.assertEqual(
            first,
            {
                "title": "Book",
                "tags": [],
                "details": {"station": "Bench"},
                "state": "Ready",
            },
        )
        second = json.loads(
            self.cli(
                "run",
                "submit",
                "--task.title",
                "Book",
                "--task.tags",
                "wood",
                "--task.tags",
                "frame",
                "--task.details.station",
                "Lathe",
            )
        )
        self.assertEqual(second["tags"], ["wood", "frame"])
        self.assertEqual(second["details"], {"station": "Lathe"})

    def test_http_missing_fresh_and_invalid(self):
        with server(self.folder, "submit", api=True) as host:
            status, body = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            request = json.loads(body)["paths"]["/submit"]["post"]["requestBody"]
            task = request["content"]["application/json"]["schema"]["properties"][
                "task"
            ]
            self.assertEqual(set(task["required"]), {"title", "details"})
            self.assertEqual(task["properties"]["tags"]["type"], "array")

            def post(**kwargs):
                return api_request(
                    host, "/submit", json.dumps({"task": {"title": "Book", **kwargs}})
                )

            for invalid in (
                {"tags": [1]},
                {"state": "Skip"},
                {"_count": 5},
                {"day": "2026-01-01"},
            ):
                self.assertEqual(post(details={}, **invalid)[0], 400)
            self.assertEqual(post()[0], 400)
            self.assertFalse(self.called.exists())
            status, body = post(details={})
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body)["tags"], [])
            status, body = post(tags=["", "A", "A"], details={"station": "Lathe"})
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body)["tags"], ["", "A", "A"])
            self.assertEqual(json.loads(body)["details"], {"station": "Lathe"})

    def test_no_arbitrary_factory_and_nested_requires_defaults(self):
        for replacement, message in [
            (
                MODULE.replace(
                    "default_factory=list",
                    "default_factory=lambda: Path('ran').touch()",
                ),
                "task.tags",
            ),
            (MODULE.replace('station: str = "Bench"', "station: str"), "task.details"),
            (
                MODULE.replace(
                    "default_factory=Details", "default_factory=lambda: Details()"
                ),
                "task.details",
            ),
            (
                MODULE.replace(
                    "field(init=False, default_factory=date.today)",
                    "field(default_factory=date.today)",
                ),
                "task.day",
            ),
        ]:
            self.file.write_text(replacement)
            self.assertIn(message, self.cli("run", "submit", "--help", status=2))
            self.assertFalse((self.folder / "ran").exists() or self.called.exists())

    def test_no_instances_until_all_controls_validate(self):
        calls = []

        @dataclass
        class Details:
            station: str = "Bench"

            def __post_init__(self):
                calls.append(self.station)

        @dataclass
        class Task:
            details: Details = field(default_factory=Details)
            tags: list[str] = field(default_factory=list)
            private_id: int = field(init=False, default_factory=lambda: len(calls))

        received = []

        def submit(task: Task, count: int):
            received.append(task)
            return count

        plan = _worker._handler(
            submit,
            _worker.resolved_signature(submit),
            "form",
            None,
            lambda value: value,
        )
        form = _native.desktop_form(plan)
        self.assertEqual(calls, [])
        self.assertEqual(form.submit({"count": "bad"})["status"], "invalid")
        self.assertEqual(calls, [])
        for expected in (1, 2):
            self.assertEqual(form.submit({"count": "2"})["status"], "ok")
            self.assertEqual(len(calls), expected)
            self.assertEqual(received[-1].private_id, expected)
        self.assertIsNot(received[0].details, received[1].details)
        self.assertIsNot(received[0].tags, received[1].tags)
