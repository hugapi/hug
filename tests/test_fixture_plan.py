"""Installed interface plans disclose check scope without starting any adapter."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _fixture_plan, _fixtures, _native
from test_runtime import HUG

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class FixturePlan(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug plan "))
        )
        self.marker = self.root / "imported"
        self.source = self.root / "file.py"
        self.fixture = self.root / "file.quote.hug.json"
        self.source.write_text(
            f"from pathlib import Path\nPath({str(self.marker)!r}).touch()\n"
            "import missing_plan_dependency\n"
            "def quote(weight: float): return weight * 1.25\n",
            encoding="utf-8",
        )

    def invoke(self, target="quote", *, status=0, options=("--plan", "--json")):
        before = set(self.root.iterdir())
        result = subprocess.run(
            [HUG, "test", target, "--interfaces", *options],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_BROWSER="unavailable"),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )
        self.assertFalse(self.marker.exists())
        self.assertEqual(before, set(self.root.iterdir()))
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            self.assertTrue(result.stderr.strip())
            return None
        self.assertFalse(result.stderr)
        return json.loads(result.stdout)

    def test_quotes_match_the_selected_checks_and_do_not_print_values(self):
        shutil.copytree(EXAMPLES / "quotes", self.root, dirs_exist_ok=True)
        report = self.invoke("file.py:quote_shipping")
        notes = report.pop("notes")
        self.assertEqual(
            [(note["case"], note["parameter"]) for note in notes],
            [(1, 1), (2, 1), (3, 1)],
        )
        self.assertTrue(all("10.0" in note["message"] for note in notes))
        self.assertNotIn("weight", str(notes))
        self.assertNotIn("Domestic", str(notes))
        self.assertRegex(report.pop("revision"), r"^[0-9a-f]{64}$")
        self.assertEqual(
            report,
            {
                "version": 1,
                "executed": False,
                "runtime_checked": False,
                "requires_trust": True,
                "external_effects": "unknown",
                "reset": "fresh_process_and_directory_per_check",
                "doctest": False,
                "docs": False,
                "presentation": False,
                "cases": [
                    {
                        "index": i,
                        "source": "example",
                        "adapters": ["python", "cli", "http"],
                        "expectation": "returns",
                    }
                    for i in (1, 2, 3)
                ]
                + [
                    {
                        "index": 4,
                        "source": "explicit",
                        "adapters": ["http"],
                        "expectation": "error",
                    }
                ],
            },
        )

    def configure(self, case, **extra):
        self.fixture.write_text(json.dumps({"version": 1, "cases": [case], **extra}))

    def test_explicit_wires_keep_doctest_and_docs_without_browser_or_qt_startup(self):
        inputs = {"weight": "CANARY"}
        self.configure(
            {"native": inputs, "browser": inputs, "expect": "CANARY"},
            docs="CANARY docs",
        )
        report = self.invoke()
        self.assertEqual(report, self.invoke(options=("--plan",)))
        self.assertTrue(report["doctest"])
        self.assertTrue(report["docs"])
        self.assertFalse(report["presentation"])
        self.assertEqual(
            report["cases"],
            [
                {
                    "index": 1,
                    "source": "explicit",
                    "adapters": ["browser", "native"],
                    "expectation": "returns",
                }
            ],
        )
        settings = self.root / "file.hug.toml"
        settings.write_bytes(b"")
        empty = self.invoke()
        self.assertTrue(empty["presentation"])
        self.assertNotEqual(empty["revision"], report["revision"])
        settings.write_text('[quote]\ntitle = "CANARY"\n')
        self.assertNotEqual(self.invoke()["revision"], empty["revision"])

    def test_plan_rechecks_source_and_companion_changes(self):
        self.configure({"example": "CANARY", "adapters": ["http", "python"]})
        self.invoke(status=2)
        companion = self.root / "file.quote.examples.json"
        case = {
            "id": "CANARY",
            "inputs": {"weight": 1734},
            "expectation": {"kind": "returns", "value": 12.5},
        }
        companion.write_text(json.dumps({"version": 1, "cases": [case]}))
        report = self.invoke()
        self.assertEqual(report["cases"][0]["adapters"], ["python", "http"])
        (note,) = report["notes"]
        self.assertEqual((note["case"], note["parameter"]), (1, 1))
        self.assertNotIn("1734", str(note))
        companion.write_bytes(companion.read_bytes() + b"\n")
        self.assertNotEqual(report["revision"], self.invoke()["revision"])
        self.source.write_text(
            self.source.read_text(encoding="utf-8").replace("weight", "mass"),
            encoding="utf-8",
        )
        self.invoke(status=2)
        self.fixture.write_text('{"version":1, "cases":[], "cases":["CANARY"]}')
        self.invoke(status=2)

    def test_revision_binds_only_consumed_files_and_selected_function(self):
        self.source.write_bytes(self.source.read_bytes() + b"\ndef other(): pass\n")
        self.configure({"http": {}, "expect": 0})
        original = self.invoke()
        (self.root / "file.quote.examples.json").write_text("garbage")
        (self.root / "file.hug.toml").write_text("garbage")
        self.assertEqual(original, self.invoke())
        shutil.copyfile(self.fixture, self.root / "file.other.hug.json")
        shutil.copyfile(self.fixture, self.root / "second.quote.hug.json")
        shutil.copyfile(self.source, self.root / "second.py")
        revisions = {
            self.invoke(target)["revision"]
            for target in ("file.py:quote", "file.py:other", "second.py:quote")
        }
        self.assertEqual(len(revisions), 3)
        self.assertIn(original["revision"], revisions)
        for path in (self.source, self.fixture):
            raw = path.read_bytes()
            path.write_bytes(raw + b"\r\n")
            self.assertNotEqual(
                original["revision"], self.invoke("file.py:quote")["revision"]
            )
            path.write_bytes(raw)
        self.assertEqual(original, self.invoke("file.py:quote"))

    def test_plan_and_execution_take_one_snapshot_of_each_input(self):
        example = {
            "id": "tiny",
            "inputs": {"weight": 1},
            "expectation": {"kind": "returns", "value": 1.25},
        }
        companion = self.root / "file.quote.examples.json"
        companion.write_text(json.dumps({"version": 1, "cases": [example]}))
        selected = {"example": "tiny", "adapters": ["native", "browser"]}
        self.configure(selected)
        settings = b'[quote]\ntitle="Reviewed"\n'
        (self.root / "file.hug.toml").write_bytes(settings)
        original = self.source.read_bytes()
        stub = self.source.with_suffix(".pyi")
        declaration = b"def quote(weight: float) -> float: ...\n"
        stub.write_bytes(declaration)
        opened = []
        real_open = Path.open

        def track(path, *args, **kwargs):
            if path.parent == self.root:
                opened.append(path)
            return real_open(path, *args, **kwargs)

        for operation in (_fixture_plan.plan, _fixtures.run):
            with (
                self.subTest(operation=operation.__name__),
                patch.object(Path, "open", track),
                patch.object(
                    _native, "presentation_source", wraps=_native.presentation_source
                ) as snapshot,
                patch.object(_fixtures, "_ready", return_value=True) as ready,
                patch.object(_fixtures, "_check", return_value=True) as check,
                patch("builtins.print"),
            ):
                opened.clear()
                self.assertEqual(operation(self.source, "quote", HUG), 0)
                self.assertCountEqual(
                    opened, [self.source, self.fixture, companion, stub]
                )
                snapshot.assert_called_once_with(self.source)
                if operation is _fixture_plan.plan:
                    ready.assert_not_called()
                    check.assert_not_called()
                else:
                    self.assertEqual(check.call_count, 2)
                    for call in check.call_args_list:
                        self.assertEqual(call.args[1], original)
                        self.assertEqual(call.args[-1], settings)
                        self.assertEqual(call.kwargs["stub"], declaration)

    def test_missing_or_conflicting_options_never_start_a_fixture(self):
        self.invoke(status=2)
        self.fixture.mkdir()
        self.invoke(status=2)
        self.fixture.rmdir()
        self.configure({"python": {"weight": 1}, "expect": 1.25})
        for options in (
            ("--json", "--json"),
            ("--plan", "--plan"),
            ("--plan", "--show-result"),
        ):
            with self.subTest(options=options):
                self.invoke(status=2, options=options)
