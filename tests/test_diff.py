"""Compare single-function source reports without importing the project."""

import json
import os
import subprocess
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
