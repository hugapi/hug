"""HOPE 320. Check real public applications with a disposable installed pair."""

import importlib.util
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_fixture_sessions import ALL

ROOT = Path(__file__).resolve().parents[1]
drill = runpy.run_path(str(ROOT / "benchmarks/ecosystem/postcards.py"))
SHOP = drill["SHOP"]
check = drill["check"]
FULL = ALL and all(importlib.util.find_spec(name) for name in ("idna", "PIL"))


class Postcards(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_color_correction_names_the_position_without_echoing_the_value(self):
        import hug

        proof = runpy.run_path(str(SHOP / "cards.py"))["proof"]
        for color in ("private", "rgb(999,0,0)", "rgb(9999999999999999999999,0,0)"):
            with self.subTest(color=color), self.assertRaises(hug.InputError) as caught:
                proof(["red", color])
            self.assertEqual(caught.exception.field, "colors")
            self.assertIn("Check color 2.", caught.exception.message)
            self.assertNotIn(color, caught.exception.message)
        self.assertEqual(proof(["red", "blue"])["swatches"][0]["level"], 29)

    def test_reject_invalid_strip_before_import(self):
        script = self.folder / "cards.py"
        marker = self.folder / "imported"
        script.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
            + (SHOP / script.name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        fixture = self.folder / "cards.proof.hug.json"
        shutil.copyfile(SHOP / fixture.name, fixture)
        target = "cards.py:proof"
        self.assertTrue(
            drill["planned"](check(self.folder, target, "--plan"), "example")
        )
        self.assertFalse(marker.exists())
        data = json.loads(fixture.read_text())
        for colors in ([], ["red", 1], {"first": "red"}):
            with self.subTest(colors=colors):
                data["cases"][0]["inputs"]["colors"] = colors
                fixture.write_text(json.dumps(data))
                for options in (["--plan"], []):
                    result = check(self.folder, target, *options)
                    self.assertEqual(result["code"], 2)
                    if options and not result["report"]:
                        self.assertIn("Cannot plan this fixture", result["diagnostic"])
                    else:
                        self.assertEqual(result["report"]["status"], "not_executed")
                        self.assertEqual(result["report"]["checks"], [])
                    self.assertFalse(marker.exists())

    @unittest.skipUnless(FULL, "requires curses, Flutter, MCP, idna and Pillow")
    def test_detect_and_restore(self):
        for target in drill["EDITS"]:
            with self.subTest(target=target):
                results = drill["exercise"](target)
                self.assertTrue(drill["verified"](target, results), results)
                broken = results["broken"]["report"]["checks"]
                mcp = next(row for row in broken if row["adapter"] == "mcp")
                mcp["reason"] = "check MCP tool selection, startup and schema"
                self.assertFalse(drill["verified"](target, results))

    @unittest.skipUnless(
        ALL and importlib.util.find_spec("idna"), "requires app, MCP and idna"
    )
    def test_generated_applications(self):
        for operation, options, inputs, expected in (
            (
                "idna.encode",
                ["--required-only", "--bytes", "ascii"],
                {"s": "bücher.example"},
                "xn--bcher-kva.example",
            ),
            (
                "datetime.date.isoformat",
                ["--construct"],
                {"new_year": 2028, "new_month": 2, "new_day": 29},
                "2028-02-29",
            ),
            ("statistics.mean", ["--json-input", "data"], {"data": "[2, 4, 9]"}, 5),
        ):
            with self.subTest(operation=operation):
                name = operation.split(".")[-1]
                script = self.folder / f"{name}.py"
                subprocess.run(
                    [
                        drill["HUG"],
                        "adapt",
                        operation,
                        *options,
                        "--output",
                        script.name,
                    ],
                    cwd=self.folder,
                    check=True,
                    capture_output=True,
                    timeout=30,
                    env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_STUB_PATH=""),
                )
                case = {
                    "name": "Converted",
                    "inputs": inputs,
                    "expect": expected,
                    "adapters": list(drill["EVIDENCE"]),
                }
                script.with_suffix(f".{name}.hug.json").write_text(
                    json.dumps({"version": 1, "cases": [case]})
                )
                target = f"{script.name}:{name}"
                plan = check(self.folder, target, "--plan")
                self.assertTrue(drill["planned"](plan, "example"), plan)
                run = check(self.folder, target)
                self.assertTrue(drill["matches"](run, plan["report"]["revision"]), run)

    @unittest.skipUnless(FULL, "requires curses, Flutter, MCP, idna and Pillow")
    def test_owned_image_session_agrees_across_interfaces(self):
        from hug._objects import ObjectSession
        from hug._workflow_function import draft

        session = ObjectSession()
        original = session.call(
            "PIL.Image", "new", ["RGB", [40, 30], "red"], {}, approval="once"
        )
        session.invoke(original, "resize", [[16, 12]], {}, approval="once")
        source = session.source()
        options = draft(source, {"op": "function_options"})["options"]
        width = next(
            p for p in options["inputs"] if p["label"] == "result_2 · argument 1[0]"
        )
        generated = draft(
            source,
            {
                "op": "function_preview",
                "revision": options["revision"],
                "name": "sample",
                "parameters": {width["id"]: "width"},
                "projection": "image",
                "result": "result_2",
            },
        )["source"]
        path = self.folder / "app.py"
        path.write_text(generated)
        fixture = {
            "version": 1,
            "cases": [
                {
                    "name": "Small",
                    "inputs": {"width": 7},
                    "expect": ["RGB", [7, 12], [255, 0, 0]],
                    "adapters": list(drill["EVIDENCE"]),
                }
            ],
        }
        (self.folder / "app.sample.hug.json").write_text(json.dumps(fixture))
        target = "app.py:sample"
        before = check(self.folder, target)
        revision = before["report"]["revision"]
        self.assertTrue(drill["matches"](before, revision), before)
        path.write_text(generated.replace("'red'", "'blue'"))
        changed = check(self.folder, target)
        self.assertTrue(drill["matches"](changed, revision, broken=True), changed)
        path.write_text(generated)
        restored = check(self.folder, target)
        self.assertTrue(drill["matches"](restored, revision), restored)
