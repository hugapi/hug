"""Exercise the standalone CSV and PNG examples through the installed CLI."""

import base64
import csv
import html
import importlib.util
import io
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import request, server

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
HAS_IMAGES = bool(
    importlib.util.find_spec("packaging") and importlib.util.find_spec("PIL")
)
PLUS = "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAAAAACoBHk5AAAAFElEQVR4nGP8z8D4n4GJAQEYkUQASl4EBTRI6jYAAAAASUVORK5CYII="


class Utilities(unittest.TestCase):
    def submit(self, name, values, *, multiline=False):
        with server(self.root, name) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            self.assertNotIn('type="file"', page)
            if multiline:
                self.assertRegex(page, r'<textarea rows="8"[^>]*name="text"[^>]*>')
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            status, _, result = request(
                host, dict(values, _hug_csrf=token), Cookie=cookie.split(";")[0]
            )
            self.assertEqual(status, 200)
            return html.unescape(
                re.search(r'<pre id="hug-result"[^>]*>(.*?)</pre>', result, re.DOTALL)[
                    1
                ]
            )

    def select(self, example, *, settings=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        shutil.copy(EXAMPLES / example / "file.py", self.root)
        if settings is None:
            shutil.copy(EXAMPLES / example / "file.hug.toml", self.root)
        else:
            (self.root / "file.hug.toml").write_text(settings, encoding="utf-8")

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result

    def test_csv_choices_and_quoted_rows(self):
        self.select("csv_tool")
        data = (
            'code;name;notes\n001;"Oak, Inc.";"two\nlines"\n002;  Cedar ;"say ""hi"""'
        )
        result = self.cli(
            "run",
            "convert_csv",
            data,
            "--source",
            "semicolon",
            "--target",
            "comma",
            "--trim",
        )
        self.assertEqual(
            list(csv.reader(io.StringIO(result.stdout))),
            [
                ["code", "name", "notes"],
                ["001", "Oak, Inc.", "two\nlines"],
                ["002", "Cedar", 'say "hi"'],
            ],
        )
        self.assertEqual(self.cli("run", "convert_csv", "x, y").stdout, "x\t y\n")
        self.assertIn("0 failed", self.cli("test", "convert_csv").stdout)
        rejected = self.cli("run", "convert_csv", "x", "--target", "pipe", status=2)
        self.assertIn("invalid_choice", rejected.stderr)
        self.assertFalse(rejected.stdout)

    def test_csv_rejects_invalid_quoting_and_never_opens_paths(self):
        self.select("csv_tool")
        (self.root / "data.csv").write_text("secret,record")
        self.assertEqual(
            self.cli("run", "convert_csv", "data.csv").stdout, "data.csv\n"
        )
        rejected = self.cli("run", "convert_csv", '"unclosed', status=1)
        self.assertIn("Check the CSV near line 1", rejected.stderr)
        self.assertFalse(rejected.stdout)

    def test_csv_form(self):
        self.select("csv_tool")
        values = {
            "text": '001;"Oak, Inc.";  paid \r\n002;Pine;pending',
            "source": "semicolon",
            "target": "comma",
            "trim": "true",
        }
        self.assertEqual(
            self.submit("convert_csv", values, multiline=True).splitlines(),
            ['001,"Oak, Inc.",paid', "002,Pine,pending"],
        )

    def test_inspect_example_settings_without_json(self):
        for example, target, button in (
            ("csv_tool", "convert_csv", "Convert CSV"),
            ("image_tool", "png_to_text", "Convert PNG to text"),
        ):
            with self.subTest(target=target):
                self.select(example)
                report = self.cli("inspect", target, "--presentation").stdout
                self.assertIn(button, report)
                self.assertIn("Wrap result  false  (file.hug.toml)", report)
                if target == "convert_csv":
                    self.assertIn("text rows  8  (file.hug.toml)", report)

    def test_rows_rejected_on_choice_and_number_before_serving(self):
        for example, target, field in (
            ("csv_tool", "convert_csv", "source"),
            ("shipping", "calculate_shipping", "weight"),
        ):
            with self.subTest(target=target):
                key = f"[{target}.fields.{field}]"
                self.select(example, settings=f"{key}\nrows = 8\n")
                for command in (
                    ("inspect", target, "--presentation"),
                    ("ui", "--no-open", target),
                ):
                    error = self.cli(*command, status=2)
                    self.assertIn(
                        f"{key} rows: use a plain str text field", error.stderr
                    )
                    self.assertNotIn("http://", error.stdout)

    def test_csv_guide_exports_both_tools_without_settings_files(self):
        self.select("csv_tool")
        for name in ["app.py", "app.hug.toml", "README.md"]:
            shutil.copy(EXAMPLES / "csv_tool" / name, self.root)
        self.cli("docs", ".", "--build", "site")
        site = self.root / "site"
        guide = (site / "index.html").read_text(encoding="utf-8")
        for module, name in [("app", "spreadsheet_to_csv"), ("file", "convert_csv")]:
            self.assertIn(f"hug ui {name}", guide)
            self.assertIn(f"hug ui --web {name}", guide)
            self.assertTrue(
                (site / "reference" / module / name / "index.html").is_file()
            )
        self.assertFalse(list(site.rglob("*.toml")))

    def test_spreadsheet_form_accepts_multiline_pastes(self):
        self.select("csv_tool")
        shutil.copy(EXAMPLES / "csv_tool" / "app.py", self.root)
        guide = (EXAMPLES / "csv_tool/README.md").read_text(encoding="utf-8")
        cells = guide.split("```text\n", 1)[1].split("\n```", 1)[0]
        rows = guide.split("```csv\n", 1)[1].split("\n```", 1)[0]
        for name, source, expected in (
            ("spreadsheet_to_csv", cells, rows),
            ("convert_csv", rows, cells),
        ):
            with self.subTest(name=name):
                result = self.submit(
                    name, {"text": source.replace("\n", "\r\n")}, multiline=True
                )
                self.assertEqual(result.splitlines(), expected.splitlines())
                self.assertEqual(self.cli("run", name, source).stdout, expected + "\n")

    def test_image_metadata_works_before_installation(self):
        self.select("image_tool")
        functions = json.loads(self.cli("list", "--json").stdout)["functions"]
        self.assertEqual([f["name"] for f in functions], ["png_to_text"])
        report = json.loads(self.cli("inspect", "png_to_text", "--json").stdout)
        self.assertEqual(report["script"]["requires_python"], ">=3.11")
        self.assertEqual(report["script"]["dependencies"], ["pillow"])
        self.assertEqual(
            [field["control"] for field in report["fields"]],
            ["text", "number", "checkbox"],
        )
        if not HAS_IMAGES:
            result = self.cli("run", "png_to_text", PLUS, status=2)
            self.assertIn(sys.executable, result.stderr)
            self.assertFalse(result.stdout)
        self.assertCountEqual(
            [p.name for p in self.root.iterdir()], ["file.py", "file.hug.toml"]
        )

    @unittest.skipUnless(HAS_IMAGES, "requires hug[scripts] and Pillow")
    def test_upload_uses_original_bytes_and_the_same_thumbnail_rules(self):
        spec = importlib.util.spec_from_file_location(
            "file", EXAMPLES / "image_tool/file.py"
        )
        images = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(images)
        with patch.dict(sys.modules, {"file": images}):
            upload = runpy.run_path(str(EXAMPLES / "image_tool/app.py"))[
                "upload_thumbnail"
            ]

        original = base64.b64decode(PLUS)
        expected = images.png_to_text(PLUS, size=2, invert=True)
        with patch.object(
            images, "b64decode", side_effect=AssertionError("Unexpected base64 decode")
        ):
            self.assertEqual(upload(original, size=2, invert=True), expected)
            self.assertEqual(images.render_png(original, size=2, invert=True), expected)
        with self.assertRaises(images.InvalidSize):
            images.render_png(original, size=81)
        with self.assertRaisesRegex(images.InvalidPNG, "24,000"):
            images.render_png(bytes(24_001))
        with self.assertRaises(images.InvalidPNG):
            images.render_png(original[:-1])

    @unittest.skipUnless(HAS_IMAGES, "requires hug[scripts] and Pillow")
    def test_png_thumbnail_and_inversion(self):
        self.select("image_tool")
        plus = self.cli("run", "png_to_text", PLUS)
        self.assertEqual(plus.stdout, "    @@\n    @@\n@@@@@@@@@@\n    @@\n    @@\n")
        inverse = self.cli("run", "png_to_text", PLUS, "--invert")
        self.assertEqual(inverse.stdout.splitlines()[0], "@@@@  @@@@")
        small = self.cli("run", "png_to_text", PLUS, "--size", "1")
        self.assertEqual(len(small.stdout.rstrip("\n")), 2)
        self.assertIn("0 failed", self.cli("test", "png_to_text").stdout)
        self.assertEqual(
            self.submit("png_to_text", {"png": PLUS, "size": "40"}),
            plus.stdout.rstrip("\n"),
        )

    @unittest.skipUnless(HAS_IMAGES, "requires hug[scripts] and Pillow")
    def test_png_rejects_paths_and_unbounded_output(self):
        self.select("image_tool")
        (self.root / "icon.png").write_bytes(base64.b64decode(PLUS))
        rejected = self.cli("run", "png_to_text", "icon.png", status=1)
        self.assertIn("base64-encoded still PNG", rejected.stderr)
        self.assertFalse(rejected.stdout)
        oversized = self.cli("run", "png_to_text", PLUS, "--size", "81", status=1)
        self.assertIn("1 to 80", oversized.stderr)
