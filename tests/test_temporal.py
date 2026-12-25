"""Exercise local date and time binding through the installed wheel."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

SOURCE = """\
from datetime import date, datetime, time
from pathlib import Path

def schedule(day: date, start: time, /, *, end: datetime):
    Path("called").touch()
    assert type(day) is date and type(start) is time and type(end) is datetime
    assert start.tzinfo is end.tzinfo is None
    return " ".join([day.isoformat(), start.isoformat(timespec="milliseconds"),
                     end.isoformat(timespec="milliseconds")])

def defaults(day: date = date(2024, 2, 29), start: time = time(8, 30, 15, 123000),
             /, *, end: datetime = datetime(2024, 2, 29, 10, 0, 2, 456000)):
    return schedule(day, start, end=end)
"""
VALUES = {
    "day": "2024-02-29",
    "start": "08:30:15.123",
    "end": "2024-02-29T10:00:02.456",
}
CODES = {"day": "invalid_date", "start": "invalid_time", "end": "invalid_datetime"}


class TemporalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "file.py").write_text(SOURCE)

    def cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, "run", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr if code else result.stdout.strip()

    def test_static_controls_without_imports(self):
        (self.root / "file.py").write_text("raise AssertionError\n" + SOURCE)
        result = subprocess.check_output(
            [HUG, "inspect", "schedule", "--json"], cwd=self.root, timeout=10
        )
        self.assertEqual(
            [(f["name"], f["control"]) for f in json.loads(result)["fields"]],
            [("day", "date"), ("start", "time"), ("end", "datetime-local")],
        )

    def test_positional_only_and_keyword_only_cli(self):
        issues = self.cli(
            "schedule", "1900-02-29", "24:00", "--end", "2025-02-29T00:00", code=2
        )
        for field, code in CODES.items():
            self.assertIn(f"{field} / {code}", issues)
        self.assertFalse((self.root / "called").exists())
        self.assertEqual(
            self.cli(
                "schedule", "2000-02-29", "07:05", "--end", "2000-02-29T08:00:01.2"
            ),
            "2000-02-29 07:05:00.000 2000-02-29T08:00:01.200",
        )
        self.assertEqual(self.cli("defaults"), " ".join(VALUES.values()))
        self.assertEqual(
            self.cli("defaults", "--start", "09:00:00.01"),
            "2024-02-29 09:00:00.010 2024-02-29T10:00:02.456",
        )

    def test_http_requires_local_iso_strings_before_dispatch(self):
        invalid = {
            "day": [
                "0000-01-01",
                "10000-01-01",
                "2023-02-29",
                "2024-04-31",
                "20240102",
                "2024-1-01",
            ],
            "start": [
                "24:00",
                "10:60",
                "01:01:60",
                "05:00.1",
                "05:00:00.0001",
                "01:02Z",
                "01:02+01:00",
                "1:02",
            ],
            "end": [
                "2024-02-29",
                "2024-02-29 12:34",
                "2024-02-29T12:34Z",
                "2024-02-29T12:34-05:00",
                "1900-02-29T10:20",
                "2024-01-01T00:00:00.1234",
            ],
        }
        with server(self.root, "schedule", api=True) as host:
            for field, values in invalid.items():
                for value in [*values, "", None, 123, True, [], {}]:
                    with self.subTest(field=field, value=value):
                        body = json.dumps({**VALUES, field: value})
                        status, raw = api_request(host, "/schedule", body)
                        self.assertEqual(status, 400, raw)
                        issues = json.loads(raw)["errors"]
                        self.assertEqual(
                            [(e["field"], e["code"]) for e in issues],
                            [(field, CODES[field])],
                        )
            self.assertFalse((self.root / "called").exists())
            body = {
                "day": "0001-01-01",
                "start": "00:00",
                "end": "9999-12-31T23:59:59.999",
            }
            status, raw = api_request(host, "/schedule", json.dumps(body))
            self.assertEqual(status, 200, raw)
            self.assertEqual(
                json.loads(raw), "0001-01-01 00:00:00.000 9999-12-31T23:59:59.999"
            )

    def test_defaults_must_round_trip_without_data_loss(self):
        for annotation, default in (
            ("date", "datetime(2024, 2, 29)"),
            ("time", "time(7, 0, fold=1)"),
            ("time", "time(7, 0, microsecond=1)"),
            ("datetime", "datetime(2024, 2, 29, tzinfo=timezone.utc)"),
        ):
            with self.subTest(default=default):
                (self.root / "file.py").write_text(
                    "from datetime import date, datetime, time, timezone\n"
                    f"def bad(value: {annotation} = {default}): raise AssertionError\n"
                )
                self.assertIn("value", self.cli("bad", code=2))

    def test_schema_and_defaults(self):
        with server(self.root, "defaults", api=True) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            operation = json.loads(raw)["paths"]["/defaults"]["post"]
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            self.assertFalse(schema.get("required"))
            props = schema["properties"]
            self.assertEqual(props["day"]["format"], "date")
            for name, value in VALUES.items():
                prop = props[name]
                self.assertEqual(prop["type"], "string")
                self.assertEqual(prop["default"], value)
                if name != "day":
                    self.assertNotIn(prop.get("format"), ("time", "date-time"))
                    self.assertRegex(value, prop["pattern"])
                    self.assertNotRegex(value + "Z", prop["pattern"])
            status, raw = api_request(host, "/defaults", "{}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), " ".join(VALUES.values()))

    def test_form_controls_and_error_codes(self):
        with server(self.root, "defaults") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            for name, kind in {
                "day": "date",
                "start": "time",
                "end": "datetime-local",
            }.items():
                control = re.search(rf'<input [^>]*name="{name}"[^>]*>', page)[0]
                self.assertIn(f'type="{kind}"', control)
                self.assertIn(f'value="{VALUES[name]}"', control)
                if name != "day":
                    self.assertIn('step="0.001"', control)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            cookie = cookie.split(";")[0]
            form = {
                "_hug_csrf": token,
                "day": "2100-02-29",
                "start": "09:00Z",
                "end": "yesterday",
            }
            status, _, error = request(host, form, Cookie=cookie)
            self.assertEqual(status, 400)
            for code in CODES.values():
                self.assertIn(f'data-code="{code}"', error)
            self.assertFalse((self.root / "called").exists())
            form.update(day="2000-02-29", start="07:00", end="2000-02-29T08:15:00.012")
            status, _, result = request(host, form, Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn("2000-02-29 07:00:00.000 2000-02-29T08:15:00.012", result)
