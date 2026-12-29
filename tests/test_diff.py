"""Compare single-function source reports without importing the project."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path


class DiffTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug diff ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        scripts = Path(sysconfig.get_path("scripts"))
        default = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.binary = Path(os.environ.get("HUG_BIN", default)).resolve()
        self.file = self.root / "file.py"

    def cli(self, *args, status=0):
        result = subprocess.run(
            [self.binary, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "missing"), PATH=""),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        self.assertNotIn("sensitive-string", result.stdout + result.stderr)
        if status == 2:
            self.assertTrue(result.stderr)
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def save(self, filename, source):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n' + source,
            encoding="utf-8",
        )
        snapshot = self.cli("inspect", "file.py:quote", "--json")
        (self.root / filename).write_text(snapshot, encoding="utf-8")
        return json.loads(snapshot)

    def compare(self, *options, status=0):
        return json.loads(
            self.cli("diff", "a.json", "b.json", "--json", *options, status=status)
        )

    def test_literal_security_scope_change_requires_review_without_importing(self):
        source = """
import hug
shop = hug.auth.oauth2(verify, name="Shop", authorization_url="/authorize",
                       token_url="/token", scopes={"read": "Read", "edit": "Edit"})
@hug.get("/quote", requires=shop.require("read"))
def quote() -> int: pass
"""
        before = self.save("a.json", source)
        self.assertEqual(
            before["authored_security"], [{"scheme": "Shop", "scopes": ["read"]}]
        )
        self.save("b.json", source.replace('require("read")', 'require("edit")'))
        changes = self.compare("--strict", status=1)["changes"]
        self.assertIn("authored_security", {change["kind"] for change in changes})

    def test_file_limits_and_picker_hints_require_review(self):
        code = """from typing import Annotated
import hug
def quote(data: Annotated[bytes, hug.File(max_bytes=128, accept="image/png")]) -> str: pass
"""
        baseline = self.save("a.json", code)
        self.save("b.json", code)
        self.assertEqual(self.compare("--strict")["changes"], [])
        for revision, kinds in (
            (code.replace("128", "64"), {"file_limit"}),
            (code.replace(', accept="image/png"', ""), {"file_accept"}),
            (
                code.replace("128", "49152").replace("image/png", "text/plain"),
                {"file_limit", "file_accept"},
            ),
        ):
            self.save("b.json", revision)
            changes = self.compare("--strict", status=1)["changes"]
            self.assertEqual({change["kind"] for change in changes}, kinds)
            self.assertTrue(all(c["field"] == "data" and c["review"] for c in changes))
            self.assertNotIn("image/png", json.dumps(changes))
        plain = "def quote(data: str) -> str: pass"
        for old, new, change in (
            (plain, code, "file_added"),
            (code, plain, "file_removed"),
        ):
            self.save("a.json", old)
            self.save("b.json", new)
            changes = self.compare("--strict", status=1)["changes"]
            self.assertIn(change, [c["kind"] for c in changes if c["review"]])
        self.save("a.json", code)
        del baseline["fields"][0]["file"]
        (self.root / "b.json").write_text(json.dumps(baseline), encoding="utf-8")
        self.cli("diff", "a.json", "b.json", "--strict", status=2)
        for invalid in (
            None,
            {"max_bytes": 0, "accept": None},
            {"max_bytes": 49153, "accept": None},
            {"max_bytes": 128, "accept": "sensitive-string"},
        ):
            baseline["fields"][0]["file"] = invalid
            (self.root / "b.json").write_text(json.dumps(baseline), encoding="utf-8")
            self.cli("diff", "a.json", "b.json", "--strict", status=2)

    def test_source_output_fields_are_complete_or_unknown(self):
        code = """import hug
from dataclasses import dataclass
@dataclass
class Post:
    _secret: str
    title: str
def quote() -> hug.Page[Post]: pass
"""
        for annotation in ("Post", "list[Post]", "hug.Page[Post]"):
            snap = self.save("a.json", code.replace("hug.Page[Post]", annotation))
            self.assertEqual(snap["output_fields"], [{"name": "title", "type": "str"}])
            self.assertTrue(snap["signature"].endswith(" -> " + annotation))
            self.assertNotIn("_secret", json.dumps(snap))
        for unknown in (
            code + "hug = object()",
            code + "Post = object()",
            code + "str = object()",
            code.replace("import hug", "import other as hug"),
            code.replace("title: str", "title: str = make_title()"),
            code.replace("title: str", "title: str\n    extra: Mystery"),
            code.replace("class Post:", "class Post(Base):"),
        ):
            with self.subTest(source=unknown):
                self.assertNotIn("output_fields", self.save("b.json", unknown))
                self.assertIn(
                    "unknown",
                    [c["kind"] for c in self.compare("--strict", status=1)["changes"]],
                )
        self.save("b.json", code.replace("title: str", "title: int"))
        self.assertEqual(
            self.compare("--strict", status=1)["changes"][0]["kind"], "output_type"
        )
        self.save("b.json", code.replace("title: str", "_title: str"))
        self.assertEqual(
            self.compare("--strict")["changes"][0]["kind"], "output_removed"
        )
        for value in (
            None,
            [{"name": "_private", "type": "str"}],
            snap["output_fields"] * 2,
            [{"name": "title", "type": "?"}],
        ):
            (self.root / "b.json").write_text(
                json.dumps({**snap, "output_fields": value})
            )
            self.cli("diff", "a.json", "b.json", status=2)

    def test_nested_public_fields_match_runtime_and_dotted_diff_paths(self):
        code = """import hug
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class Contact:
    name: str
    _email: str

@dataclass
class Receipt:
    owner: Contact
    units: int

def quote() -> hug.Page[Receipt]:
    return hug.Page([Receipt(Contact("Ada", "demo@example.org"), 2)], None)
"""
        before = self.save("a.json", code)
        self.assertEqual(
            before["output_fields"],
            [
                {
                    "name": "owner",
                    "type": "record",
                    "fields": [{"name": "name", "type": "str"}],
                },
                {"name": "units", "type": "int"},
            ],
        )
        text = self.cli("inspect", "file.py:quote")
        self.assertRegex(text, r"(?m)^ +owner\.name +str$")
        self.assertNotIn("_email", text + json.dumps(before))
        self.assertNotIn("demo@example.org", text + json.dumps(before))

        # Renaming a private field changes neither the public record nor its diff.
        self.save("b.json", code.replace("_email", "_address"))
        self.assertEqual(self.compare("--strict")["changes"], [])
        public = code.replace("_email", "email")
        self.save("b.json", public)
        report = self.compare("--strict", status=1)
        (added,) = report["changes"]
        self.assertEqual(
            (added["kind"], added["field"]), ("output_added", "owner.email")
        )
        self.assertEqual(
            report,
            json.loads(self.cli("inspect", "quote", "--against", "a.json", "--json")),
        )
        self.assertIn(
            "owner.email", self.cli("diff", "a.json", "b.json", "--strict", status=1)
        )

        self.save("b.json", code.replace("name: str", "name: int"))
        (changed,) = self.compare("--strict", status=1)["changes"]
        self.assertEqual(
            (changed["kind"], changed["field"]), ("output_type", "owner.name")
        )
        self.save("b.json", code.replace("name: str", "name: Unknown"))
        self.assertIn(
            "unknown",
            {c["kind"] for c in self.compare("--strict", status=1)["changes"]},
        )

        # Only these trusted runs use Python, after removing the import trap.
        for source, owner in (
            (code, {"name": "Ada"}),
            (public, {"name": "Ada", "email": "demo@example.org"}),
        ):
            self.file.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [self.binary, "run", "file.py:quote"],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                json.loads(result.stdout),
                {
                    "items": [{"owner": owner, "units": 2}],
                    "next_cursor": None,
                },
            )

    def test_malformed_nested_records_do_not_disclose_untrusted_fields(self):
        source = """from dataclasses import dataclass
@dataclass
class Contact:
    name: str
@dataclass
class Receipt:
    owner: Contact
def quote() -> Receipt: pass
"""
        snapshot = self.save("a.json", source)
        (owner,) = snapshot["output_fields"]
        (name,) = owner["fields"]
        chain = []
        for _ in range(8):
            chain = [{**owner, "fields": chain}]
        invalid = [
            [{"name": "owner", "type": "record"}],
            [{**owner, "fields": None}],
            [{**owner, "type": "str"}],
            [{**owner, "fields": [name, name]}],
            [{**owner, "fields": [{**name, "name": "_private"}]}],
            [{**owner, "fields": [{**name, "name": "owner.email"}]}],
            [{**owner, "fields": [{**name, "type": "sensitive-string"}]}],
            [
                {
                    **owner,
                    "fields": [{"name": f"f{i}", "type": "str"} for i in range(512)],
                }
            ],
            chain,
        ]
        for i, fields in enumerate(invalid):
            with self.subTest(case=i):
                (self.root / "b.json").write_text(
                    json.dumps({**snapshot, "output_fields": fields}), encoding="utf-8"
                )
                error = self.cli("diff", "a.json", "b.json", "--strict", status=2)
                self.assertIn("Invalid function snapshot", error)
                self.assertNotIn("_private", error)

    def test_ignore_layout_and_report_choice_default_without_source(self):
        code = 'def quote(speed: Literal["standard", "express"]="standard"): pass'
        self.save("a.json", code)
        self.save("b.json", "\n\n" + code.replace("=", " = "))
        self.assertEqual(self.compare("--strict")["changes"], [])
        self.save("b.json", code.replace('="standard"', '="express"'))
        self.file.unlink()
        (change,) = self.compare()["changes"]
        self.assertEqual((change["kind"], change["field"]), ("default", "speed"))
        self.assertIn(change["message"], self.cli("diff", "a.json", "b.json"))

    def test_added_removed_and_narrowed_inputs_and_against_match(self):
        self.save("a.json", 'def quote(old: int, speed: Literal["slow", "fast"]): pass')
        self.save("b.json", 'def quote(speed: Literal["fast"], rush: bool=False): pass')
        report = self.compare("--strict", status=1)
        self.assertTrue(report["review"])
        self.assertIn("--rush", self.cli("diff", "a.json", "b.json"))
        self.assertEqual(
            {(c["kind"], c["field"]) for c in report["changes"]},
            {("removed", "old"), ("added", "rush"), ("choices_removed", "speed")},
        )
        inline = self.cli("inspect", "quote", "--against", "a.json", "--json")
        self.assertEqual(json.loads(inline), report)

    def test_type_requiredness_control_and_order(self):
        self.save("a.json", "def quote(x: int, y: bool): pass")
        self.save("b.json", "def quote(y: bool=False, *, x: str): pass")
        kinds = {c["kind"] for c in self.compare()["changes"]}
        self.assertEqual(kinds, {"type", "control", "required", "order", "binding"})

    def test_visibility_and_unknowns_fail_strict_without_disclosing_data(self):
        code = 'def quote(api_key: Literal["sensitive-string"]="sensitive-string", value=get()): pass'
        self.save("a.json", "__all__=[]\n" + code)
        self.save("b.json", code)
        report = self.compare("--strict", status=1)
        self.assertEqual(report, self.compare())
        self.assertEqual(
            [c["kind"] for c in report["changes"]], ["visibility", "unknown", "unknown"]
        )
        self.assertIn(
            "redacted", self.cli("diff", "--strict", "b.json", "b.json", status=1)
        )

    def test_direct_registrations_change_without_signature_change(self):
        body = "def quote(x: int): pass"
        self.save("a.json", 'import hug\n@hug.cli("quote")\n' + body)
        self.save(
            "b.json", "import hug\n" + body + '\nhug.post("/sensitive-string")(quote)'
        )
        report = self.compare("--strict", status=1)
        self.assertEqual(
            [c["kind"] for c in report["changes"]],
            ["surface_removed", "surface_added", "unknown"],
        )
        self.assertIn("hug.cli", report["changes"][0]["message"])
        self.assertIn("hug.post", report["changes"][1]["message"])
        self.assertEqual(
            report,
            json.loads(self.cli("inspect", "quote", "--against", "a.json", "--json")),
        )

    def test_summary_and_registration_order(self):
        body = 'def quote(x: int): "A quote."'
        self.save(
            "a.json",
            "import hug\n" + body + '\nhug.ui("/")(quote)\nhug.get("/api")(quote)',
        )
        self.save(
            "b.json",
            "import hug\n"
            + body.replace("A quote.", "Another quote.")
            + '\nhug.get("/api")(quote)\nhug.ui("/")(quote)',
        )
        (change,) = self.compare("--strict")["changes"]
        self.assertEqual(change["kind"], "summary")
        self.assertNotIn("Another quote.", self.cli("diff", "a.json", "b.json"))

    def test_reject_bad_snapshots_without_echoing_values(self):
        snapshot = self.save("a.json", "def quote(x: int): pass")
        for update in [
            {"version": 200},
            {"authored_surfaces": ["sensitive-string"]},
            {"authored_surfaces": ["cli", "cli"]},
            {"authored_surfaces": "cli"},
            {"doc": []},
            {"evidence": "runtime"},
            {"target": "other.py:quote"},
            {"fields": [*snapshot["fields"], *snapshot["fields"]]},
            {"fields": [{"name": "_sensitive-string"}]},
        ]:
            with self.subTest(update=update):
                (self.root / "b.json").write_text(
                    json.dumps(snapshot | update), encoding="utf-8"
                )
                self.cli("diff", "a.json", "b.json", status=2)
        (self.root / "b.json").write_text("sensitive-string", encoding="utf-8")
        self.cli("diff", "a.json", "b.json", status=2)
        self.cli("diff", status=2)
        self.assertIn("Usage", self.cli("diff", "--help"))


if __name__ == "__main__":
    unittest.main()
