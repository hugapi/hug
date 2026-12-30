"""Compare saved registrations offline and verify public fields against HTTP."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

APP = """
from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Person:
    name: str
    _email: str

@dataclass
class User(Person):
    pass

@hug.get("/users")
@hug.get("/directory", include=["name"])
@hug.get("/empty", include=[])
def users() -> list[User]:
    Path("called").touch()
    return [User("Ada", "contact@example.org")]
"""


class RuntimeDiffTests(unittest.TestCase):
    def test_gathering_contract_changes(self):
        source = """import hug
app = hug.Group()
@app.post("/add")
def add(a:int)->int:
    return a
hug.mount(app)
"""
        before = self.export(source)
        for mode in ("embedded", "form"):
            changed = self.export(
                source.replace('"/add"', f'"/add", inputs={{"a":"{mode}"}}')
            )
            self.assertIn(
                "locations",
                [c["kind"] for c in self.compare(before, changed, status=1)["changes"]],
            )
        changed = self.export(source.replace("Group()", "Group(validation_status=422)"))
        self.assertIn(
            "validation_status",
            [c["kind"] for c in self.compare(before, changed, status=1)["changes"]],
        )

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.script = self.root / "app.py"
        self.binary = Path(os.environ.get("HUG_BIN", HUG)).resolve()

    def export(self, source, *selection, openapi=False):
        self.script.write_text(source)
        result = subprocess.run(
            [
                HUG,
                "inspect",
                "--runtime",
                "app.py",
                *selection,
                "--openapi" if openapi else "--json",
            ],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertNotIn("_email", result.stdout)
        self.assertNotIn("contact@example.org", result.stdout)
        self.assertFalse((self.root / "called").exists())
        return json.loads(result.stdout)

    def compare(self, before, after, *, status=0, text=False, strict=True):
        for filename, value in [("before.json", before), ("after.json", after)]:
            (self.root / filename).write_text(json.dumps(value))
        self.script.write_text('open("imported","w").close()')
        args = [self.binary, "diff", "before.json", "after.json"]
        if strict:
            args.append("--strict")
        if not text:
            args.append("--json")
        result = subprocess.run(
            args,
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "absent"), PATH=""),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("private-marker", result.stdout + result.stderr)
        if status == 2:
            self.assertTrue(result.stderr)
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertFalse(result.stderr)
        if text:
            return result.stdout
        report = json.loads(result.stdout)
        self.assertEqual(report["evidence"], "runtime")
        return report

    def test_effective_heads_and_explicit_sibling_precedence(self):
        source = """
from pathlib import Path
import hug

api = hug.Group(auto_head=True)

@api.get("/items/{item}", timeout_ms=500)
def read(item: int) -> int:
    Path("called").touch()
    return item

@api.get("/slow", auto_head=False)
def slow() -> int:
    Path("called").touch()
    return 0

hug.mount(api)
"""
        automatic = self.export(source)
        get, slow, head = automatic["bindings"]
        self.assertEqual(slow["name"], "/slow")
        self.assertEqual(head, get | {"kind": "head"})
        self.assertEqual(self.export(source, "read")["bindings"], [get, head])
        disabled = self.export(source.replace("auto_head=True", "auto_head=False"))
        (removed,) = self.compare(automatic, disabled)["changes"]
        self.assertEqual(removed["kind"], "binding_removed")
        self.assertEqual(removed["binding"], {"kind": "head", "name": "/items/{item}"})
        (added,) = self.compare(disabled, automatic, status=1)["changes"]
        self.assertEqual(added["kind"], "binding_added")
        self.assertEqual(added["binding"], removed["binding"])

        explicit = (
            source
            + """
@hug.head("/items/{item}", status=204)
def inspect_item(item: int) -> None:
    Path("called").touch()
"""
        )
        read, _, selected = self.export(explicit)["bindings"]
        self.assertEqual(selected["kind"], "head")
        self.assertEqual(selected["function"], "inspect_item")
        self.assertEqual(selected["statuses"], [204])
        self.assertNotIn("timeout_ms", selected)
        self.assertEqual(self.export(explicit, "read")["bindings"], [read])
        doc = self.export(explicit, "read", openapi=True)
        self.assertEqual(list(doc["paths"]["/items/{item}"]), ["get"])

    def test_request_body_limits_compare_in_bytes_and_reject_forged_values(self):
        source = """
from pathlib import Path
import hug

@hug.post("/items", max_body_size=2 * 1024**2)
@hug.put("/items", max_body_size=2 * 1024**2)
@hug.patch("/items", max_body_size=2 * 1024**2)
def save(quantity: int) -> int:
    Path("called").touch()
    return quantity
"""
        large = self.export(source)
        default = self.export(source.replace(", max_body_size=2 * 1024**2", ""))
        for binding in default["bindings"]:
            self.assertEqual(binding["max_body_size"], 65536)
        changes = self.compare(large, default, status=1)["changes"]
        self.assertEqual(
            [change["binding"]["kind"] for change in changes], ["patch", "post", "put"]
        )
        for change in changes:
            self.assertEqual(change["kind"], "max_body_size")
            self.assertIn("from 2097152 bytes to 65536 bytes", change["message"])
            self.assertTrue(change["review"])
        self.assertEqual(self.compare(default, default)["changes"], [])
        self.assertTrue(self.compare(default, large, status=1)["review"])
        previous = json.loads(json.dumps(default))
        del previous["bindings"][0]["max_body_size"]
        (unknown,) = self.compare(previous, default, status=1)["changes"]
        self.assertIn("unknown", unknown["message"])
        first, *rest = default["bindings"]
        for altered in [
            {"kind": "get"},
            *(
                {"max_body_size": value}
                for value in (
                    None,
                    True,
                    0,
                    -1,
                    64 * 1024**2 + 1,
                    1.5,
                    "private-marker",
                )
            ),
        ]:
            self.compare(
                default, default | {"bindings": [first | altered, *rest]}, status=2
            )

    def test_oauth_scopes_in_runtime_snapshot_and_diff(self):
        source = """
from pathlib import Path
import hug

def verify(token, *, scopes):
    Path("called").touch()
    raise PermissionError

shop = hug.auth.oauth2(verify, name="Shop", authorization_url="/authorize",
                      token_url="/token", scopes={"read": "Read", "edit": "Edit"})

@hug.get("/inventory", requires=shop.require("read"))
def inventory() -> int:
    Path("called").touch()
    return 1
"""
        before = self.export(source)
        after = self.export(source.replace('require("read")', 'require("edit")'))
        (binding,) = before["bindings"]
        self.assertEqual(binding["security_schemes"], ["Shop"])
        self.assertEqual(binding["security_scopes"], {"Shop": ["read"]})
        (change,) = self.compare(before, after, status=1)["changes"]
        self.assertEqual(change["kind"], "security_scopes")
        binding["security_scopes"] = {"Other": ["private-marker"]}
        self.compare(before, after, status=2)

    def test_declared_subclass_expansion_agrees_with_projected_bytes(self):
        old = self.export(APP)
        new = self.export(
            APP.replace("    _email: str", "").replace("    pass", "    email: str")
        )
        with server(self.root, "app.py", dev=True) as host:
            for path, record in [
                ("/users", {"name": "Ada", "email": "contact@example.org"}),
                ("/directory", {"name": "Ada"}),
                ("/empty", {}),
            ]:
                status, body = api_request(host, path)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), [record])

        report = self.compare(old, new, status=1)
        self.assertEqual(report, self.compare(old, new, strict=False))
        (change,) = report["changes"]
        self.assertEqual(change["binding"], {"kind": "get", "name": "/users"})
        self.assertEqual((change["kind"], change["field"]), ("output_added", "email"))
        self.assertIn("GET /users email", self.compare(old, new, status=1, text=True))
        (removed,) = self.compare(new, old)["changes"]
        self.assertEqual(removed["kind"], "output_removed")

    def test_patterns_match_required_scalars_and_do_not_compete_for_paths(self):
        snapshot = self.export("""
import hug
from typing import Literal

@hug.get("/books/{shelf}/{item}")
@hug.post("/books/{shelf}/{item}")
def book(shelf: Literal["art", "science"], item: int) -> int:
    return item
""")
        self.assertEqual(self.compare(snapshot, snapshot)["changes"], [])
        first, second = snapshot["bindings"]
        moved = snapshot | {
            "bindings": [
                b | {"name": "/library/{shelf}/{item}"} for b in (first, second)
            ]
        }
        self.assertEqual(
            sorted(
                change["kind"]
                for change in self.compare(snapshot, moved, status=1)["changes"]
            ),
            ["binding_added"] * 2 + ["binding_removed"] * 2,
        )
        for path in ["/books/art/2", "/books/{item}/2"]:
            specific = snapshot | {"bindings": [first | {"name": path}, second]}
            self.assertEqual(self.compare(specific, specific)["changes"], [])
        for forged in [
            {"kind": "ui"},
            {"name": "/books/{shelf}/{shelf}"},
            {"name": "/books/{shelf}/{unknown}"},
            {"name": "/books/{item}/{shelf}"},
            {"kind": "stream", "name": "/books/art/2"},
            {"inputs": [first["inputs"][0]]},
            *(
                {
                    "inputs": [
                        first["inputs"][0] | {"choices": choices},
                        first["inputs"][1],
                    ]
                }
                for choices in [None, [], ["."], ["x%"], ["private-marker/next"]]
            ),
            *(
                {"inputs": [first["inputs"][0], first["inputs"][1] | change]}
                for change in (
                    {"type": "strings"},
                    {"type": "optional[int]"},
                    {"required": False},
                    {"default": "4"},
                )
            ),
        ]:
            with self.subTest(forged=forged):
                self.compare(
                    snapshot,
                    snapshot | {"bindings": [first | forged, second]},
                    status=2,
                )
        for prefix in ("/books", "/books/art", "/books/art/example"):
            self.compare(
                snapshot, snapshot | {"assets": [[prefix, "public"]]}, status=2
            )

    def test_composed_method_and_command_contracts(self):
        source = """
import hug
group = hug.Group()
@group.put("/items/{sku}", status=201, inputs={"region": ("header","X-Region")})
def replace(sku: int, region: str) -> int:
    raise AssertionError
users = hug.Group("users")
@users.cli("list",aliases=["ls"])
def listing() -> int:
    raise AssertionError
group.include(users)
hug.mount(group)
"""
        before = self.export(source)
        after = self.export(
            source.replace("X-Region", "Region")
            .replace("201", "202")
            .replace('"ls"', '"all"')
        )
        changes = self.compare(before, after, status=1)["changes"]
        self.assertEqual(
            {c["kind"] for c in changes}, {"aliases", "locations", "statuses"}
        )

    def test_order_line_moves_and_method_identity(self):
        old = self.export(APP)
        moved = self.export("\n\n" + APP)
        moved["bindings"].reverse()
        self.assertEqual(self.compare(old, moved)["changes"], [])
        moved["bindings"][0]["kind"] = "post"
        report = self.compare(old, moved, status=1)
        self.assertEqual(
            [change["kind"] for change in report["changes"]],
            ["binding_removed", "binding_added"],
        )

    def test_resource_provider_is_opaque_even_when_unchanged(self):
        snapshot = self.export("""
import hug

def _connection(request):
    return "private-marker"

@hug.get("/count", provide={"_database": _connection})
def count(*, _database) -> int:
    return 0
""")
        report = self.compare(snapshot, snapshot, status=1)
        self.assertEqual(report, self.compare(snapshot, snapshot, strict=False))
        (change,) = report["changes"]
        self.assertEqual(change["kind"], "providers_unknown")
        self.assertTrue(change["review"])
        for name in ("_database", "_connection", "private-marker"):
            self.assertNotIn(name, json.dumps([snapshot, report]))

    def test_providers_and_unknowns(self):
        source = """
import hug

@hug.get("/report", provide={"_actor": lambda request: "reader"})
def report(*, _actor) -> str:
    return "ok"
"""
        before = self.export(source)
        output = self.compare(before, before, text=True, status=1)
        self.assertIn("Review provider behavior", output)
        self.assertIn("do not establish equivalent protection", output)
        after = self.export(
            source.replace(
                ', provide={"_actor": lambda request: "reader"}', ""
            ).replace("*, _actor", "")
        )
        (change,) = self.compare(before, after, status=1)["changes"]
        self.assertEqual(change["kind"], "providers_removed")
        for old, new in [(None, []), ([], None), (None, None)]:
            with self.subTest(old=old, new=new):
                base = after["bindings"][0]
                report = self.compare(
                    after | {"bindings": [base | {"output": old}]},
                    after | {"bindings": [base | {"output": new}]},
                    status=1,
                )
                self.assertEqual([c["kind"] for c in report["changes"]], ["unknown"])

    def test_cli_output_mode_changes_without_calling_or_identifying_formatters(self):
        source = """
from pathlib import Path
import hug

def _private_format(value):
    Path("called").touch()
    return "private-marker"

@hug.get("/summary")
@hug.cli()
def summary() -> str:
    Path("called").touch()
    return "Published"
"""
        auto = self.export(source)
        encoded = self.export(source.replace("cli()", 'cli(output="json")'))
        custom = self.export(source.replace("cli()", "cli(output=_private_format)"))
        for snapshot, mode in [(auto, "auto"), (encoded, "json"), (custom, "custom")]:
            command, route = snapshot["bindings"]
            self.assertEqual(command["cli_output"], mode)
            self.assertNotIn("cli_output", route)
            self.assertNotIn("_private_format", json.dumps(snapshot))
            self.assertNotIn("private-marker", json.dumps(snapshot))
        self.assertEqual(self.compare(auto, auto)["changes"], [])
        (change,) = self.compare(auto, encoded, status=1)["changes"]
        self.assertEqual(change["binding"], {"kind": "cli", "name": "summary"})
        self.assertEqual(change["kind"], "cli_output")
        self.assertIn("from auto to json", change["message"])
        (opaque,) = self.compare(custom, custom, status=1)["changes"]
        self.assertEqual(opaque["kind"], "unknown")
        self.assertIn("formatter", opaque["message"])
        for before, after in [(custom, auto), (encoded, custom)]:
            changes = self.compare(before, after, status=1)["changes"]
            self.assertEqual({c["kind"] for c in changes}, {"cli_output", "unknown"})

    def test_missing_and_invalid_cli_output_evidence(self):
        current = self.export("import hug\n@hug.cli()\ndef summary() -> str: ...")
        (command,) = current["bindings"]
        legacy = current | {"bindings": [command.copy()]}
        del legacy["bindings"][0]["cli_output"]
        for before, after in [(legacy, current), (current, legacy), (legacy, legacy)]:
            (gap,) = self.compare(before, after, status=1)["changes"]
            self.assertEqual(gap["kind"], "unknown")
            self.assertIn("CLI output mode missing", gap["message"])
        for bad in [
            {"cli_output": None},
            {"cli_output": "private-marker"},
            {"kind": "get", "name": "/summary"},
        ]:
            self.compare(current, current | {"bindings": [command | bad]}, status=2)

    def test_input_changes_and_redaction(self):
        source = """
import hug
from typing import Literal

@hug.cli()
def ship(speed: Literal["slow", "express"] = "slow") -> int:
    return 1
"""
        before = self.export(source)
        after = self.export(source.replace('= "slow"', '= "express"'))
        (change,) = self.compare(before, after)["changes"]
        self.assertEqual(change["kind"], "default")
        revised = self.export(
            source.replace("slow", "fast").replace("ship(", "ship(weight: float, ")
        )
        changes = self.compare(before, revised, status=1)["changes"]
        self.assertEqual(
            {c["kind"] for c in changes},
            {"choices_removed", "choices_added", "input_added", "default"},
        )
        field = after["bindings"][0]["inputs"][0]
        field.update(default=None, choices=None)
        before["bindings"][0]["inputs"][0]["default"] = "private-marker"
        self.assertIn("redacted", self.compare(before, after, status=1, text=True))

    def test_scalar_list_and_nested_output_changes(self):
        source = """
import hug
from dataclasses import dataclass

@dataclass
class Person:
    name: str

@dataclass
class Record:
    owner: Person

@hug.get("/records")
def records() -> Record:
    raise AssertionError
"""
        before = self.export(source)
        after = self.export(
            source.replace("name: str", "name: str\n    email: str").replace(
                "-> Record", "-> list[Record] | None"
            )
        )
        changes = self.compare(before, after, status=1)["changes"]
        self.assertEqual(
            [(c["kind"], c["field"]) for c in changes],
            [("output_kind", None), ("output_added", "owner.email")],
        )
        scalar = self.export(source.replace("-> Record", "-> float"))
        integer = self.export(source.replace("-> Record", "-> int"))
        (change,) = self.compare(scalar, integer, status=1)["changes"]
        self.assertEqual(change["kind"], "output_kind")
        del integer["bindings"][0]["output_kind"]
        (change,) = self.compare(scalar, integer, status=1)["changes"]
        self.assertEqual(change["kind"], "unknown")

    def test_input_order_and_requiredness_without_exposing_values(self):
        source = """
import hug

@hug.post("/calculate")
def calculate(amount: int, count: int, legacy: bool) -> int:
    return amount * count
"""
        before = self.export(source)
        after = self.export(
            source.replace(
                "amount: int, count: int, legacy: bool",
                "count: int, amount: float = 1.0",
            )
        )
        changes = self.compare(before, after, status=1)["changes"]
        self.assertEqual(
            {c["kind"] for c in changes}, {"input_removed", "type", "order", "required"}
        )

    def test_malformed_and_mixed_evidence_fail_without_echoing_data(self):
        snapshot = self.export(APP)
        item = snapshot["bindings"][0]
        for update in [
            {"version": 3},
            {"evidence": "source"},
            {"bindings": [item, item]},
            {"bindings": [item | {"name": "/private-marker\x1b[2J"}]},
            {"bindings": [item | {"name": "/private-marker\u202e"}]},
            {"bindings": [item | {"output": ["a._private-marker"]}]},
            {"bindings": [item | {"output": ["a", "a"]}]},
            {"bindings": [item | {"providers": -1}]},
            {"bindings": [{k: v for k, v in item.items() if k != "output"}]},
        ]:
            with self.subTest(update=update):
                self.compare(snapshot, snapshot | update, status=2)

    def test_nested_fields_distinguish_nullable_required_and_type(self):
        source = """
from dataclasses import dataclass
import hug

@dataclass
class Address:
    zip_code: str

@dataclass
class Parcel:
    address: Address
    discount: int

@hug.post("/quote")
def quote(parcel: Parcel) -> int:
    raise AssertionError
"""
        before = self.export(source)
        nullable = source.replace("discount: int", "discount: int | None")
        after = self.export(nullable)
        for old, new, message in [
            (before, after, "now accepts null"),
            (after, before, "no longer accepts null"),
        ]:
            (change,) = self.compare(old, new, status=1)["changes"]
            self.assertEqual(change["field"], "parcel.discount")
            self.assertEqual(change["kind"], "nullability")
            self.assertIn(message, self.compare(old, new, text=True, status=1))
        revised = self.export(
            nullable.replace("zip_code: str", "zip_code: int").replace(
                "int | None", "int | None = None"
            )
        )
        self.assertEqual(
            [
                (c["kind"], c["field"])
                for c in self.compare(after, revised, status=1)["changes"]
            ],
            [("type", "parcel.address.zip_code"), ("required", "parcel.discount")],
        )

    def test_nested_sensitive_selection_never_displays_values(self):
        snapshot = self.export(APP)
        item = snapshot["bindings"][0]
        field = {
            "name": "parcel.key",
            "type": "optional[choices]",
            "required": False,
            "choices": ["private-marker"],
            "default": "private-marker",
        }
        before = snapshot | {"bindings": [item | {"inputs": [field]}]}
        hidden = field | {"choices": None, "default": None}
        after = snapshot | {"bindings": [item | {"inputs": [hidden]}]}
        for old, new in [(before, after), (after, before), (after, after)]:
            (change,) = self.compare(old, new, status=1)["changes"]
            self.assertEqual(
                (change["kind"], change["field"]), ("unknown", "parcel.key")
            )
            self.assertIn("redacted", self.compare(old, new, status=1, text=True))

    def test_lifespans_apply_to_application_and_default_to_zero(self):
        before = self.export(APP)
        after = self.export(
            APP
            + """
@hug.lifespan
def database():
    Path("called").touch()
    yield
"""
        )
        self.assertEqual(after["lifespans"], 1)
        legacy = before.copy()
        legacy.pop("lifespans", None)
        self.assertEqual(self.compare(legacy, before)["changes"], [])
        for old, new in [
            (legacy, after),
            (after, legacy),
            (after, after | {"lifespans": 2}),
        ]:
            (change,) = self.compare(old, new, status=1)["changes"]
            self.assertEqual(change["kind"], "lifespans")
            self.assertNotIn("binding", change)
            self.assertIn(
                "Application: lifespan count changed",
                self.compare(old, new, status=1, text=True),
            )
        for bad in [False, -1, None, "private-marker"]:
            self.compare(before, before | {"lifespans": bad}, status=2)

    def test_reject_ambiguous_or_unsafe_labels_without_printing_them(self):
        snapshot = self.export(APP)
        item = snapshot["bindings"][0]
        field = {"type": "str", "required": True, "choices": [], "default": None}
        for paths in [
            ["parcel", "parcel.weight"],
            ["parcel.weight", "parcel"],
            ["parcel..weight"],
            ["parcel."],
            [".weight"],
            ["parcel._weight"],
            ["_parcel.weight"],
            ["parcel.weight\nprivate-marker"],
            ["parcel.\u202eweight"],
        ]:
            with self.subTest(paths=paths):
                bad = item | {"inputs": [field | {"name": p} for p in paths]}
                self.compare(snapshot, snapshot | {"bindings": [bad]}, status=2)
        for delta in [
            {"name": "/users?token=private-marker"},
            {"name": "/../private-marker"},
            {"name": "//private-marker"},
            {"function": "fake\x1b[2Jprivate-marker"},
            {"kind": "cli", "name": "ship\u202eprivate-marker"},
        ]:
            self.compare(snapshot, snapshot | {"bindings": [item | delta]}, status=2)

    def test_nested_types_and_legacy_evidence(self):
        source = """
import hug
from dataclasses import dataclass
@dataclass
class Person:
    age: int
    _private: str
@dataclass
class Group:
    users: list[Person]
@hug.get("/groups")
def groups() -> Group:
    raise AssertionError
"""
        before = self.export(source)
        after = self.export(source.replace("age: int", "age: str | None"))
        item = after["bindings"][0]
        self.assertEqual(
            item["output_types"],
            {"users": "list[record]", "users.age": "optional[str]"},
        )
        (change,) = self.compare(before, after, status=1)["changes"]
        self.assertEqual(
            (change["kind"], change["field"]), ("output_type", "users.age")
        )
        self.assertIn(
            "int to optional[str]", self.compare(before, after, text=True, status=1)
        )
        for types in [
            {"users": "record"},
            item["output_types"] | {"users.age": "private-marker"},
        ]:
            self.compare(
                before, after | {"bindings": [item | {"output_types": types}]}, status=2
            )
        del item["output_types"]
        for old in [before, after]:
            self.assertEqual(
                [c["kind"] for c in self.compare(old, after, status=1)["changes"]],
                ["unknown", "unknown"],
            )

    def test_key_defaults_hidden_in_both_runtime_views(self):
        snapshot = self.export("""
import hug
from dataclasses import dataclass
@dataclass
class Parcel:
    key: int = 161803
@hug.get("/lookup")
def lookup(parcel: Parcel, key: int = 314159, public_key: int = 271828, count: int = 42) -> int:
    return count
""")
        text = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        for view in [text, json.dumps(snapshot)]:
            self.assertIn("parcel.key", view)
            self.assertIn("42", view)
            for number in ["161803", "314159", "271828"]:
                self.assertNotIn(number, view)

    def test_navigation_requires_review_even_when_registrations_are_unchanged(self):
        app = (
            APP
            + """
@hug.page("/")
def home():
    Path("called").touch()
    return hug.heading("Home")

@hug.page("/logs")
def logs():
    return hug.text("Earlier notes")
"""
        )
        original = self.export(app)
        links = [["Home", "/"], ["private-marker", "/logs"]]
        menu = self.export(app + f"\nhug.site(navigation={links!r})")
        self.assertEqual(menu["navigation"], links)
        for before, after in [
            (original, menu),
            (menu, original),
            (menu, menu | {"navigation": links[::-1]}),
            (menu, menu | {"navigation": [links[0], ["Journal", "/logs"]]}),
        ]:
            changes = self.compare(before, after, status=1)["changes"]
            self.assertIn("navigation", [c["kind"] for c in changes])
        for invalid in [None, "bad", [["x", "/users"]], links * 2, [["x", "//other"]]]:
            self.compare(menu, menu | {"navigation": invalid}, status=2)
