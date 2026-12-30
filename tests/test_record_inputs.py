"""Record constructors must never run during planning or on invalid inputs."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

SOURCE = """from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from datetime import date
from typing import Annotated
from pathlib import Path
import hug

class Speed(Enum):
    EXPRESS = "fast"
    STANDARD = "normal"

@dataclass(slots=True, frozen=True)
class Destination:
    street: Annotated[str, hug.NonEmpty()]
    _code: MissingType = "private-canary"
    def __post_init__(self):
        Path("constructed").touch()

@dataclass(kw_only=True)
class Parcel:
    destination: Destination
    tags: list[str]
    day: date
    speed: Speed = Speed.STANDARD
    discount: int | None = None
    calculated: int = field(init=False, default=4)

def quote(parcel: Parcel, /, quantity: int):
    assert type(parcel) is Parcel and type(parcel.destination) is Destination
    assert parcel.destination._code == "private-canary"
    assert type(parcel.day) is date and type(parcel.speed) is Speed
    return [parcel.destination.street, parcel.tags, parcel.day.isoformat(),
            parcel.speed.value, parcel.discount, quantity]
"""
BASE = {"destination": {"street": "30 North"}, "tags": ["A", "B"], "day": "2024-02-29"}
ARGS = [
    "--parcel.destination.street",
    "30 North",
    "--parcel.tags",
    "A",
    "--parcel.tags",
    "B",
    "--parcel.day",
    "2024-02-29",
]


class RecordInputs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE)
        self.constructed = self.root / "constructed"

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_dotted_options_follow_leaf_types(self):
        help_text = self.cli("run", "quote", "--help")
        for name in ("_code", "calculated", "private-canary"):
            self.assertNotIn(name, help_text)
        for args, path in [
            (ARGS + ["--parcel.discount", "bad"], "parcel.discount"),
            (ARGS + ["--parcel.destination.-code", "oops"], "parcel.destination"),
            (ARGS + ["--parcel.speed", "slow"], "parcel.speed"),
            (ARGS[2:], "parcel.destination.street"),
        ]:
            self.assertIn(path, self.cli("run", "quote", "2", *args, status=2))
        self.assertFalse(self.constructed.exists())
        self.assertEqual(
            json.loads(
                self.cli(
                    "run",
                    "quote",
                    "2",
                    *ARGS,
                    "--parcel.speed",
                    "fast",
                    "--parcel.discount",
                    "0",
                )
            ),
            ["30 North", ["A", "B"], "2024-02-29", "fast", 0, 2],
        )
        self.assertTrue(self.constructed.exists())

    def test_nested_validation_before_construction(self):
        with server(self.root, "quote", api=True) as host:
            for data, path in [
                (None, "parcel"),
                (BASE | {"destination": {}}, "parcel.destination.street"),
                (BASE | {"destination": {"street": " "}}, "parcel.destination.street"),
                (
                    BASE | {"destination": {"street": "N", "_code": 1}},
                    "parcel.destination",
                ),
                (BASE | {"calculated": 3}, "parcel.calculated"),
                (BASE | {"day": "2025-02-29"}, "parcel.day"),
                (BASE | {"tags": ["A", 2]}, "parcel.tags"),
                (BASE | {"discount": False}, "parcel.discount"),
            ]:
                status, body = api_request(
                    host, "/quote", json.dumps({"parcel": data, "quantity": 1})
                )
                self.assertEqual(status, 400, body)
                self.assertNotIn(b"_code", body)
                self.assertIn(path, [e["field"] for e in json.loads(body)["errors"]])
            self.assertFalse(self.constructed.exists())
            status, body = api_request(
                host, "/quote", json.dumps({"parcel": BASE, "quantity": 1})
            )
            self.assertEqual(status, 200, body)
            self.assertEqual(
                json.loads(body),
                ["30 North", ["A", "B"], "2024-02-29", "normal", None, 1],
            )

    def test_runtime_reports_paths_without_construction(self):
        self.source.write_text(
            SOURCE.replace("def quote", '@hug.post("/quote")\ndef quote')
        )
        for extra in ([], ["--json"]):
            report = self.cli("inspect", "--runtime", "file.py", *extra)
            self.assertIn("parcel.destination.street", report)
            for value in ("_code", "private-canary", "calculated"):
                self.assertNotIn(value, report)
        self.assertFalse(self.constructed.exists())

    def test_unsupported_members_have_a_path_and_no_side_effects(self):
        for declaration, message in (
            ("child: Bad", "item.child"),
            ("count: int | float", "item.count"),
            ("_actor: str", "item: private"),
            ("pin: str", "item.pin"),
            (
                "items: list[str] = field(default_factory=lambda: Path('constructed').touch())",
                "item.items",
            ),
        ):
            self.source.write_text(
                SOURCE
                + f"\n@dataclass\nclass Bad:\n    {declaration}\ndef example(item: Bad): pass\n"
            )
            action = (
                ["serve", "example"]
                if declaration.startswith("pin")
                else ["run", "example", "--help"]
            )
            self.assertIn(message, self.cli(*action, status=2))
        self.assertFalse(self.constructed.exists())

    def test_reused_metadata_runs_once_in_the_public_plan(self):
        self.source.write_text("""from __future__ import annotations
from dataclasses import dataclass
from typing import Annotated
from pathlib import Path
import hug

def checked():
    with Path("checks").open("a") as out:
        out.write("X")
    return hug.NonEmpty()

@dataclass
class Line:
    title: Annotated[str, checked()]

@hug.post("/second")
@hug.post("/first")
def choose(a: Line, b: Line) -> Line:
    raise AssertionError
""")
        self.cli("inspect", "--runtime", "file.py", "--json")
        self.assertEqual((self.root / "checks").read_text(), "X")

    def test_rejects_invalid_defaults_and_incompatible_initializers(self):
        self.source.write_text(
            SOURCE
            + """
@dataclass
class Bad:
    title: str = "default"
    def __init__(self, title):
        raise AssertionError

def first(item: Bad): pass

def second(text: Annotated[str, hug.NonEmpty()] = "   "):
    raise AssertionError
"""
        )
        for function, reason in (
            ("first", "item: unsupported"),
            ("second", "Invalid default"),
        ):
            issue = self.cli("run", function, status=2)
            self.assertIn(reason, issue)
            self.assertNotIn("Traceback", issue)

    def test_reset_and_focus_require_a_record_leaf(self):
        self.source.write_text(
            """from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Parcel:
    weight: int
    note: str

def ship(parcel: Parcel):
    Path("sent").write_text(parcel.note)

@hug.page("/")
def home():
    return hug.form(ship, clear_on_success=["parcel.weight"], focus_on_success="parcel.weight")

@hug.page("/bad")
def invalid():
    return hug.form(ship, focus_on_success="parcel")
"""
        )
        with server(self.root, "file.py", dev=True) as host:
            self.assertEqual(request(host, path="/bad")[0], 500)
            self.assertFalse((self.root / "sent").exists())
            status, cookie, html = request(host)
            self.assertEqual(status, 200)
            session = {"Cookie": cookie.split(";")[0]}
            fields = {
                "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1],
                "_hug_form": "ship",
                "parcel.weight": "42",
                "parcel.note": "fragile",
            }
            self.assertEqual(request(host, fields, **session)[0], 303)
            self.assertEqual((self.root / "sent").read_text(), "fragile")
            status, _, html = request(host, **session)
            self.assertEqual(status, 200)
            self.assertIn('name="parcel.weight" autofocus', html)
            self.assertNotIn('value="42"', html)
            self.assertIn('value="fragile"', html)

    def test_bound_total_expansion(self):
        source = SOURCE + "\n@dataclass\nclass R0:\n    value: int\n"
        for index in range(1, 7):
            source += f"@dataclass\nclass R{index}:\n" + "".join(
                f"    {name}: R{index - 1}\n" for name in "abc"
            )
        self.source.write_text(source + "def expand(root: R6): pass\n")
        self.assertIn("512", self.cli("run", "expand", "--help", status=2))
