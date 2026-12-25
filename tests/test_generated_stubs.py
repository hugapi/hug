"""Generate a tool loan form from controls, then maintain its plain Python source."""

import inspect
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

GENERATOR = os.environ.get("HUG_STUB_FIXTURE")
BODY = '''note = "reminder" if remind else "standard"
    return f"{branch} | {tool} | {days} days | {note} | {len(extras or [])} extras"'''
BASE = "Café 📚 | Bike pump | 2 days | standard | 0 extras"


@unittest.skipUnless(GENERATOR, "Set HUG_STUB_FIXTURE to the stub_fixture executable")
class GeneratedStubTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.generator = Path(GENERATOR).resolve()
        self.draft = self.fixture("draft")
        self.files = self.draft["files"]
        self.assertEqual(set(self.files), {"loans.py", "app.py"})
        self.assertEqual(list(self.root.iterdir()), [])
        self.python = self.root / "loans.py"

    def fixture(self, mode, revisions=None):
        result = subprocess.run(
            [self.generator, mode],
            input=json.dumps(revisions),
            capture_output=True,
            encoding="utf-8",
            cwd=self.root,
            check=True,
            timeout=10,
        )
        return json.loads(result.stdout)

    def command(self, *args, code=0):
        result = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout.strip() if not code else result.stderr

    def implement(self):
        source = self.files["loans.py"].encode()
        start, end = (self.draft["body"][key] for key in ("start", "end"))
        self.assertEqual(source[start:end], b"raise NotImplementedError")
        self.python.write_bytes(source[:start] + BODY.encode() + source[end:])
        (self.root / "app.py").write_bytes(self.files["app.py"].encode())

    def test_keyword_only_draft_body_and_generated_controls(self):
        self.python.write_bytes(self.files["loans.py"].encode())
        placeholder = runpy.run_path(str(self.python))["lend"]
        self.assertTrue(
            all(
                p.kind is inspect.Parameter.KEYWORD_ONLY
                for p in inspect.signature(placeholder).parameters.values()
            )
        )
        with self.assertRaises(NotImplementedError):
            placeholder(tool="Bike pump", days=2)
        self.implement()
        lend = runpy.run_path(str(self.python))["lend"]
        self.assertEqual(lend(tool="Bike pump", days=2), BASE)
        fields = json.loads(self.command("inspect", "lend", "--json"))["fields"]
        self.assertEqual(
            [f["required"] for f in fields], [True, False, True, False, False]
        )
        self.assertEqual(
            [f["control"] for f in fields],
            ["select", "text", "number", "checkbox", "nullable_repeatable_text"],
        )
        self.assertEqual(
            fields[0]["choices"], ["Bike pump", "Fruit picker", "Tile cutter"]
        )
        self.assertEqual(
            self.command("run", "lend", "--tool", "Bike pump", "--days", "2"), BASE
        )
        self.assertIn(
            "tool",
            self.command("run", "lend", "--tool", "Crane", "--days", "2", code=2),
        )
        self.assertEqual(
            self.command(
                "run",
                "lend",
                "--tool",
                "Bike pump",
                "--days",
                "2",
                "--remind",
                "--extras",
                "lock",
                "--extras",
                "basket",
            ),
            "Café 📚 | Bike pump | 2 days | reminder | 2 extras",
        )
        with server(self.root, "lend", api=True) as host:
            for tool, expected in [("Bike pump", 200), ("Crane", 400)]:
                status, response = api_request(
                    host, "/lend", json.dumps({"tool": tool, "days": 2})
                )
                self.assertEqual(status, expected, response)
                if expected == 200:
                    self.assertEqual(json.loads(response), BASE)

    def submit(self, field, tool, expected):
        with server(self.root, "app.py", dev=True) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200, page)
            self.assertIn(f'name="{field}"', page)
            self.assertIn(f">{tool}</option>", page)
            self.assertIn('value="Café 📚"', page)
            self.assertIn("<select", page)
            fields = dict(
                re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
            )
            fields.update(
                {
                    field: "2",
                    "tool": tool,
                    "branch": "Café 📚",
                    "_hug_null.extras": "true",
                }
            )
            cookie = cookie.split(";")[0]
            status, _, body = request(host, fields, Cookie=cookie)
            self.assertEqual(status, 303, body)
            status, _, body = request(host, Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn(expected, body)

    def test_follow_up_change_preserves_page_and_business_logic(self):
        self.implement()
        self.submit("days", "Bike pump", BASE)
        original = self.python.read_text(encoding="utf-8")
        changed = (
            original.replace("days: int", "loan_days: int")
            .replace("{days}", "{loan_days}")
            .replace('"Tile cutter"]', '"Tile cutter", "Soil rake"]')
        )
        before = self.files | {"loans.py": original}
        after = self.files | {"loans.py": changed}
        changes = self.fixture("review", [before, after])["impacts"]
        self.assertCountEqual(
            [(i["input"], i["kind"]) for i in changes],
            [("days", "removed"), ("loan_days", "added"), ("tool", "choices_changed")],
        )
        self.assertNotIn("Soil rake", json.dumps(changes))
        self.assertEqual(self.python.read_text(encoding="utf-8"), original)
        self.python.write_bytes(changed.encode())
        expected = BASE.replace("Bike pump", "Soil rake")
        self.assertIn(
            "days",
            self.command("run", "lend", "--tool", "Soil rake", "--days", "2", code=2),
        )
        self.assertEqual(
            self.command("run", "lend", "--tool", "Soil rake", "--loan-days", "2"),
            expected,
        )
        self.submit("loan_days", "Soil rake", expected)
        with server(self.root, "lend", api=True) as host:
            for field, code in [("days", 400), ("loan_days", 200)]:
                status, raw = api_request(
                    host, "/lend", json.dumps({"tool": "Soil rake", field: 2})
                )
                self.assertEqual(status, code, raw)
                if status == 200:
                    self.assertEqual(json.loads(raw), expected)
        self.assertEqual(
            (self.root / "app.py").read_bytes(), self.files["app.py"].encode()
        )
