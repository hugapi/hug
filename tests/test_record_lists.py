"""One authoritative scalar plan per repeated public row."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, field, make_dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Annotated

import hug
from hug import _native, _worker
from test_runtime import HUG, api_request, request, server

SOURCE = """from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
import hug

Path("loaded").touch()

@hug.requires_positive("minutes", field="alarm", message="Set a duration first.")
@dataclass
class Step:
    title: str
    station: Literal["Bench", "Lathe"] = "Bench"
    minutes: Annotated[int, hug.Duration("minutes")] = 0
    alarm: bool = False
    added: date = field(init=False, default_factory=date.today)

@dataclass
class Batch:
    steps: list[Step] = field(default_factory=list)

def prepare(steps: list[Step]) -> list[str]:
    Path("ran").touch()
    return [item.title + ":" + item.station for item in steps]

def record(batch: Batch) -> list[str]:
    return prepare(batch.steps)
"""


def handler(fn):
    return _worker._handler(
        fn, _worker.resolved_signature(fn), "ui", None, lambda x: x, local_form=True
    )


class RecordLists(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.folder / "tasks.py"
        self.file.write_text(SOURCE)
        self.ran = self.folder / "ran"

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.folder,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_import_free_and_named_json(self):
        for fn, name in [("prepare", "steps"), ("record", "batch.steps")]:
            plan = json.loads(self.cli("inspect", fn, "--json"))
            (parent,) = plan["fields"]
            self.assertEqual(parent["name"], name)
            self.assertEqual(parent["control"], "repeatable_record")
            self.assertEqual(parent["type"], "list[Step]")
            self.assertEqual(parent["required"], fn == "prepare")
            self.assertEqual(
                [f["name"] for f in parent["item_fields"]],
                ["title", "station", "minutes", "alarm"],
            )
            self.assertEqual(parent["item_fields"][1]["choices"], ["Bench", "Lathe"])
            self.assertEqual(parent["item_fields"][2]["duration_unit"], "minutes")
        self.assertFalse((self.folder / "loaded").exists())
        self.assertIn("--steps", self.cli("run", "prepare", "--help"))
        for value in [
            '[{"title":"","title":"X"}]',
            "{}",
            '[{"title":"ok","added":"2020-01-01"}]',
            '[{"_secret":"x"}]',
            "[] trailing",
            json.dumps([{"title": "ok"}] * 33),
        ]:
            self.cli("run", "prepare", "--steps", value, status=2)
        for value, name in [
            ({"minutes": "1"}, "minutes"),
            ({"station": "wrong"}, "station"),
            ({"alarm": True}, "alarm"),
        ]:
            issue = self.cli(
                "run",
                "record",
                "--batch.steps",
                json.dumps([{"title": "a"}, {"title": "b", **value}]),
                status=2,
            )
            self.assertIn("batch.steps[1]." + name, issue)
        self.assertFalse(self.ran.exists())
        self.assertEqual(json.loads(self.cli("run", "record")), [])
        rows = [{"title": "007", "station": "Lathe"}, {"title": "A"}]
        self.assertEqual(
            json.loads(self.cli("run", "prepare", "--steps", json.dumps(rows))),
            ["007:Lathe", "A:Bench"],
        )

    def test_post_and_schema(self):
        with server(self.folder, "record", api=True) as host:
            _, body = api_request(host, "/openapi.json")
            request = json.loads(body)["paths"]["/record"]["post"]["requestBody"]
            batch = request["content"]["application/json"]["schema"]["properties"][
                "batch"
            ]
            items = batch["properties"]["steps"]
            self.assertEqual(items["maxItems"], 32)
            self.assertEqual(items["default"], [])
            self.assertEqual(items["items"]["required"], ["title"])
            self.assertFalse(items["items"]["additionalProperties"])
            self.assertNotIn("added", items["items"]["properties"])
            for bad in [{"minutes": -1}, {"alarm": True}]:
                status, body = api_request(
                    host,
                    "/record",
                    json.dumps(
                        {"batch": {"steps": [{"title": "ok"}, {"title": "bad", **bad}]}}
                    ),
                )
                self.assertEqual(status, 400, body)
                self.assertIn(("batch.steps[1]." + next(iter(bad))).encode(), body)
            self.assertFalse(self.ran.exists())
            status, body = api_request(
                host, "/record", '{"batch":{"steps":[{"title":"part"}]}}'
            )
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body), ["part:Bench"])

    def test_row_constructors_and_predicates_are_deferred(self):
        events = []

        class Mode(Enum):
            PRIME = "Prime"
            PAINT = "Paint"

        def check(count):
            events.append("checked")
            return count > 0

        @hug.require(check, field="count", message="Enter a count.")
        @dataclass
        class Step:
            count: Annotated[int, hug.Range(ge=0)]
            mode: Mode
            day: date | None
            _stamp: int = field(
                init=False, default_factory=lambda: events.append("created")
            )

        def apply(steps: list[Step]) -> int:
            events.append("called")
            self.assertIs(steps[0].mode, Mode.PRIME)
            self.assertIsNone(steps[0].day)
            self.assertEqual(steps[1].day, date(2025, 1, 1))
            return sum(x.count for x in steps)

        form = _native.desktop_form(handler(apply))
        a = {"count": "1", "mode": "Prime", "_hug_null.day": "true"}
        b = {"count": "2", "mode": "Paint", "day": "2025-01-01"}
        good = {"steps": [a, b]}
        form.submit(good, validate_only=True)
        for row in [
            {"count": "-1"},
            {"count": "invalid"},
            {"day": "invalid"},
            {"mode": "invalid"},
            {"_stamp": "123"},
        ]:
            self.assertEqual(
                form.submit({"steps": [a, {**b, **row}]})["status"], "invalid"
            )
        self.assertEqual(form.submit({"steps": [a] * 33})["status"], "invalid")
        self.assertEqual(events, [])
        issue = form.submit({"steps": [a, {**b, "count": "0"}]})
        self.assertEqual(issue["errors"], {"steps[1].count": "Enter a count."})
        self.assertEqual(events, ["checked", "checked"])
        events.clear()
        self.assertEqual(form.submit(good), {"status": "ok", "value": 3})
        self.assertEqual(events, ["checked", "checked", "created", "created", "called"])

    def test_unsupported_inputs(self):
        for fields in [
            [("value", str), ("_actor", str)],
            [("password", str)],
            [("tags", list[str])],
            [("child", make_dataclass("Inner", [("name", str)]))],
            [(f"n{i}", str) for i in range(17)],
        ]:
            item = make_dataclass("Row", fields)

            def apply(steps: list[item]):
                raise AssertionError

            with self.assertRaises((TypeError, ValueError)):
                handler(apply)

    def test_html_recovers_exact_draft_and_links_indexed_feedback(self):
        with server(self.folder, "prepare") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("Enter a JSON array", page)
            csrf = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]

            def submit(items):
                return request(
                    host,
                    {"_hug_csrf": csrf, "steps": json.dumps(items)},
                    Cookie=cookie.split(";")[0],
                )

            status, _, page = submit(
                [{"title": "</textarea><script>bad</script>", "minutes": -1}]
            )
            self.assertEqual(status, 400, page[:300])
            self.assertIn("steps[0].minutes", page)
            self.assertIn('-field-steps"', page)
            self.assertIn("&lt;/textarea&gt;", page)
            self.assertNotIn("<script>bad</script>", page)
            self.assertFalse(self.ran.exists())
            status, _, page = submit([{"title": "fixed"}])
            self.assertEqual(status, 200, page[:300])
            self.assertTrue(self.ran.exists())

    def test_limit_and_public_correction_scope(self):
        @dataclass
        class Row:
            title: str

        def keep(rows: list[Row]) -> int:
            if rows and (path := rows[0].title):
                raise hug.InputError(path, "An explicit correction.")
            return len(rows)

        form = _native.desktop_form(handler(keep))
        self.assertEqual(form.submit({"rows": [{"title": ""}] * 32})["value"], 32)
        for path in [
            "rows[0]._hidden",
            "rows[-1].title",
            "rows[01].title",
            "rows[32].title",
        ]:
            result = form.submit({"rows": [{"title": path}]})
            self.assertEqual(result["status"], "failed")
            self.assertNotIn("An explicit correction.", str(result))
        result = form.submit({"rows": [{"title": "rows[0].title"}]})
        self.assertEqual(result["errors"], {"rows[0].title": "An explicit correction."})
