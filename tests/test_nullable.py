"""Nullable values must remain distinct from omissions and falsey inputs."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

from test_runtime import HUG, api_request, request, server

SOURCE = """\
from __future__ import annotations

from datetime import date, datetime, time
from enum import Enum
from pathlib import Path
from typing import Literal

class Speed(Enum):
    ROAD = "road"
    AIR = "air"

def describe(count: int | None, active: None | bool, /, *,
             ratio: float | None = 1.5, note: str | None = "default",
             flag: bool | None = True,
             size: Literal["large", "small"] | None = "small",
             speed: Speed | None = Speed.ROAD, tag: list[str] | None = None,
             day: date | None = date(2028, 2, 29), at: time | None = None,
             end: datetime | None = None):
    Path("called").touch()
    return {
        "count": count, "active": active, "ratio": ratio, "flag": flag,
        "note": note, "size": size, "tag": tag,
        "speed": speed.name if speed is not None else None,
        "day": day.isoformat() if day is not None else None,
        "at": at.isoformat() if at is not None else None,
        "end": end.isoformat() if end is not None else None,
    }
"""
DEFAULTS = {
    "count": None,
    "active": None,
    "ratio": 1.5,
    "flag": True,
    "note": "default",
    "size": "small",
    "speed": "ROAD",
    "tag": None,
    "day": "2028-02-29",
    "at": None,
    "end": None,
}
VALUES = {
    "count": 0,
    "active": False,
    "ratio": 0.0,
    "flag": False,
    "note": "",
    "size": "large",
    "speed": "air",
    "tag": ["a", ""],
    "day": "2000-02-29",
    "at": "00:00:00",
    "end": "2000-02-29T12:30:00",
}


class NullableTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE)
        self.called = self.root / "called"

    def cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, "run", "describe", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr if code else result.stdout

    def test_required_cli_and_null_flags(self):
        self.assertIn("count / required", self.cli("--null-active", code=2))
        base = ["--null-count", "--null-active"]
        for duplicate in (
            ["--count", "0"],
            ["--null-active"],
            ["--flag", "--null-flag"],
            ["--null-tag", "--tag", ""],
            ["--tag", "a", "--null-tag"],
        ):
            with self.subTest(duplicate=duplicate):
                self.cli(*base, *duplicate, code=2)
        help_text = self.cli("--help")
        self.assertIn("--null-count", help_text)
        self.assertIn("--flag / --no-flag / --null-flag", help_text)
        self.assertFalse(self.called.exists())
        self.assertEqual(json.loads(self.cli(*base)), DEFAULTS)
        self.assertIs(json.loads(self.cli(*base, "--flag"))["flag"], True)
        nulls = [f"--null-{field}" for field in DEFAULTS]
        self.assertEqual(json.loads(self.cli(*nulls)), dict.fromkeys(DEFAULTS))
        result = self.cli(
            "--count",
            "0",
            "--active",
            "false",
            "--ratio",
            "0",
            "--no-flag",
            "--note",
            "",
            "--size",
            "large",
            "--speed",
            "air",
            "--tag",
            "a",
            "--tag",
            "",
            "--day",
            "2000-02-29",
            "--at",
            "00:00",
            "--end",
            "2000-02-29T12:30",
        )
        self.assertEqual(json.loads(result), VALUES | {"speed": "AIR"})

    def test_json_distinguishes_missing_null_false_zero_and_empty_list(self):
        with server(self.root, "describe", api=True) as host:

            def send(data, expected=200):
                status, raw = api_request(host, "/describe", json.dumps(data))
                self.assertEqual(status, expected, raw)
                return json.loads(raw)

            issues = send({}, 400)["errors"]
            self.assertEqual(
                {(e["field"], e["code"]) for e in issues},
                {("count", "required"), ("active", "required")},
            )
            for name, value in (
                ("count", False),
                ("active", 0),
                ("ratio", ""),
                ("flag", "false"),
                ("tag", [None]),
                ("size", "null"),
                ("speed", "AIR"),
                ("day", "2025-02-29"),
                ("at", "12:00Z"),
                ("end", "2026-01-01"),
            ):
                with self.subTest(field=name):
                    self.assertEqual(
                        send(VALUES | {name: value}, 400)["errors"][0]["field"], name
                    )
            self.assertFalse(self.called.exists())
            self.assertEqual(send({"count": None, "active": None}), DEFAULTS)
            nulls = dict.fromkeys(DEFAULTS)
            self.assertEqual(send(nulls), nulls)
            result = send(VALUES | {"tag": []})
            self.assertEqual(result, VALUES | {"tag": [], "speed": "AIR"})
            self.assertIs(result["active"], False)
            self.assertIs(type(result["count"]), int)

    def test_json_schema_describes_nullable_types_and_choices(self):
        with server(self.root, "describe", api=True) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            post = json.loads(raw)["paths"]["/describe"]["post"]
            schema = post["requestBody"]["content"]["application/json"]["schema"]
            self.assertCountEqual(schema["required"], ["count", "active"])
            fields = schema["properties"]
            types = {
                "count": "integer",
                "active": "boolean",
                "flag": "boolean",
                "ratio": "number",
                "tag": "array",
            }
            for name in DEFAULTS:
                self.assertEqual(
                    fields[name]["type"], [types.get(name, "string"), "null"]
                )
            self.assertNotIn("default", fields["count"])
            self.assertIsNone(fields["tag"]["default"])
            self.assertEqual(fields["tag"]["items"]["type"], "string")
            self.assertEqual(fields["size"]["enum"], ["large", "small", None])
            self.assertEqual(fields["speed"]["enum"], ["road", "air", None])
            self.assertEqual(fields["speed"]["default"], "road")
            self.assertEqual(fields["day"]["format"], "date")
            self.assertFalse(self.called.exists())

    def test_form_retains_draft_and_explicit_null_after_validation(self):
        def marker(page, name):
            return re.search(rf'<input [^>]*name="_hug_null\.{name}"[^>]*>', page)[0]

        with server(self.root, "describe") as host:
            status, cookie, html = request(host)
            self.assertEqual(status, 200)
            cookie = cookie.split(";")[0]
            for field in DEFAULTS:
                self.assertEqual(
                    " checked" in marker(html, field),
                    field in {"tag", "at", "end"},
                    field,
                )
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            form = {
                "_hug_csrf": token,
                "count": "bad",
                "active": "false",
                "note": "kept",
                "_hug_null.note": "true",
                "at": "11:30",
                "_hug_list.tag": "true",
                "_hug_null.end": "true",
            }
            status, _, draft = request(
                host, form | {"_hug_edit": "add:tag"}, Cookie=cookie
            )
            self.assertEqual(status, 200)
            self.assertNotIn(" checked", marker(draft, "tag"))
            self.assertIn(" checked", marker(draft, "note"))
            self.assertFalse(self.called.exists())
            status, _, error = request(host, form, Cookie=cookie)
            self.assertEqual(status, 400)
            self.assertIn('data-code="invalid_integer"', error)
            self.assertIn('value="kept"', error)
            self.assertIn(" checked", marker(error, "note"))
            self.assertNotIn(" checked", marker(error, "at"))
            self.assertNotIn(" checked", marker(error, "tag"))
            for key in ("_hug_null.count", "_hug_null.unknown"):
                bad = form | {"count": "1", key: "wrong"}
                self.assertEqual(request(host, bad, Cookie=cookie)[0], 400)
            self.assertFalse(self.called.exists())
            form["_hug_null.count"] = "true"
            status, _, page = request(host, form, Cookie=cookie)
            self.assertEqual(status, 200)
            raw = page.split('<pre id="hug-result">', 1)[1].split("</pre>", 1)[0]
            self.assertEqual(
                json.loads(unescape(raw)),
                DEFAULTS
                | {
                    "active": False,
                    "flag": False,
                    "note": None,
                    "at": "11:30:00",
                    "tag": [],
                },
            )

    def test_reserved_null_flag_collision_has_an_actionable_error(self):
        self.source.write_text(
            "def describe(count: int | None, null_count: bool = False): raise AssertionError\n"
        )
        self.assertIn("Conflicting flag --null-count", self.cli("--help", code=2))

    def test_mutable_list_default_and_ambiguous_union_are_rejected(self):
        for annotation in ("list[str] | None = []", "float | int | None"):
            self.source.write_text(
                f"def describe(value: {annotation}): raise AssertionError\n"
            )
            self.assertIn("value", self.cli("--help", code=2))

    def test_positional_name_does_not_hide_generated_negative_flag(self):
        self.source.write_text(
            "def describe(no_active: int, /, active: bool | None = True): return [no_active, active]\n"
        )
        self.assertIn("--no-active", self.cli("--help"))
        self.assertEqual(json.loads(self.cli("2", "--no-active")), [2, False])
        self.assertEqual(json.loads(self.cli("2", "--null-active")), [2, None])

    def test_unchecked_null_needs_a_selection_in_the_form(self):
        self.source.write_text(
            "from pathlib import Path\nfrom typing import Literal\n"
            'def describe(speed: Literal["ground", "air"] | None = None):\n'
            '    Path("called").touch()\n'
            '    return "absent" if speed is None else speed\n'
        )
        with server(self.root, "describe") as host:
            _, cookie, page = request(host)
            cookie = cookie.split(";")[0]
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            # A browser omits both a disabled placeholder and an unchecked checkbox.
            form = {"_hug_csrf": token}
            status, _, error = request(host, form, Cookie=cookie)
            self.assertEqual(status, 400)
            self.assertIn('aria-invalid="true"', error)
            self.assertFalse(self.called.exists())
            for data, expected in (
                ({"_hug_null.speed": "true"}, "absent"),
                ({"speed": "air"}, "air"),
            ):
                status, _, page = request(host, form | data, Cookie=cookie)
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', page)
        self.assertEqual(self.cli().strip(), "absent")
        with server(self.root, "describe", api=True) as host:
            self.assertEqual(api_request(host, "/describe", "{}"), (200, b'"absent"'))

    def test_private_nullable_parameters_cannot_be_bound_or_published(self):
        self.source.write_text(
            "from pathlib import Path\n"
            'def describe(count: int | None, _policy: str | None = "internal-canary"):\n'
            '    Path("called").touch()\n'
            "    return _policy is not None\n"
        )
        for report in (
            self.cli("--help"),
            self.report("docs", "describe"),
            self.report("inspect", "describe", "--json"),
        ):
            self.assertNotIn("_policy", report)
            self.assertNotIn("internal-canary", report)
        self.cli("--null-count", "--null--policy", code=2)
        with server(self.root, "describe", api=True) as host:
            _, schema = api_request(host, "/openapi.json")
            self.assertNotIn(b"_policy", schema)
            for hidden in ("_policy", "_hug_null.count", "_hug_null._policy"):
                bad = json.dumps({"count": 1, hidden: None})
                self.assertEqual(api_request(host, "/describe", bad)[0], 400)
        with server(self.root, "describe") as host:
            _, cookie, page = request(host)
            self.assertNotIn("_policy", page)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            form = {"_hug_csrf": token, "count": "1", "_hug_null._policy": "true"}
            self.assertEqual(request(host, form, Cookie=cookie.split(";")[0])[0], 400)
        self.assertFalse(self.called.exists())

    def report(self, *args):
        return subprocess.check_output(
            [HUG, *args],
            cwd=self.root,
            text=True,
            timeout=10,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )

    def test_runtime_inspection_and_diff_omit_private_fields(self):
        for version, hint in (("before", "int"), ("after", "int | None")):
            self.source.write_text(
                'import hug\n@hug.post("/describe")\n'
                f'def describe(count: {hint}, _policy: str | None = "internal-canary") -> int:\n'
                "    raise AssertionError\n"
            )
            snapshot = self.report("inspect", "--runtime", "file.py", "--json")
            self.assertNotIn("_policy", snapshot)
            self.assertNotIn("internal-canary", snapshot)
            (self.root / f"{version}.json").write_text(snapshot)
        report = self.report("inspect", "--runtime", "file.py")
        self.assertIn("optional[int]", report)
        self.assertNotIn("_policy", report)
        changes = json.loads(self.report("diff", "before.json", "after.json", "--json"))
        self.assertTrue(changes["review"])
        self.assertIn(
            ("count", "nullability"),
            [(c["field"], c["kind"]) for c in changes["changes"]],
        )

    def test_static_inspection_of_builtin_types_never_imports(self):
        self.source.write_text(
            "raise AssertionError\n"
            'def describe(count: "int | None", active: None | bool, ratio: float | None = None): pass\n'
        )
        raw = subprocess.check_output(
            [HUG, "inspect", "describe", "--json"], cwd=self.root, timeout=10
        )
        fields = json.loads(raw)["fields"]
        self.assertEqual(
            [f["type"] for f in fields], ["int | None", "bool | None", "float | None"]
        )
        self.assertEqual([f["required"] for f in fields], [True, True, False])
        self.assertEqual(
            [f["control"] for f in fields],
            ["nullable_number", "nullable_select", "nullable_number"],
        )
