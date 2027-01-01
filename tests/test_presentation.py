"""The hand-edited UI experiment must leave every other interface alone."""

import inspect
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._presentation import load

from test_runtime import FIXTURE, HUG, api_request, request, server

NAME = "calculate_shipping"
SETTINGS = """\
[calculate_shipping]
button = "Get quote"
order = ["international", "weight"]

[calculate_shipping.fields.weight]
label = "Weight (kg)"
hint = "Include packaging."
"""


class PresentationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "file.py"
        shutil.copy(FIXTURE, self.source)
        self.settings = self.root / "file.hug.toml"

    def test_scoped_to_sibling_and_function(self):
        self.settings.write_text(SETTINGS)
        self.assertEqual(load(self.source, "other", ["value"]), {})
        self.assertEqual(load(self.root / "other.py", NAME, []), {})
        fields = ["weight", "international"]
        settings = load(self.source, NAME, fields)
        self.assertEqual(settings["order"], ["international", "weight"])
        self.assertEqual(fields, ["weight", "international"])

    def test_top_level_requires_a_public_target_table(self):
        for raw in ('password = "canary"', '[_private]\nbutton = "canary"'):
            self.settings.write_text(raw)
            with self.assertRaisesRegex(ValueError, "public function"):
                load(self.source, NAME, ["weight", "international"])

    def test_rejects_invalid_overrides_without_echoing_values(self):
        for line in (
            'fields._actor.label = "private"',
            'fields.weight.validate = "script"',
            'fields.weight.label = ""',
            'fields.weight.hint = "line\\nbreak"',
            "fields.weight = false",
            "button = 7",
            'onclick = "execute()"',
            'roles = ["admin"]',
            'password = "canary"',
            'import = "/tmp/tool.py"',
            'order = ["weight"]',
            'order = ["weight", "weight"]',
            'order = ["weight", "_actor"]',
            "order = 1",
            'button = "canary"\nbutton = "duplicate"',
            'button = "' + "x" * 65536 + '"',
        ):
            with self.subTest(setting=line[:40]):
                self.settings.write_text(f"[{NAME}]\n{line}")
                with self.assertRaisesRegex(ValueError, "file.hug.toml") as error:
                    load(self.source, NAME, ["weight", "international", "_actor"])
                self.assertNotIn("canary", str(error.exception))

    def test_stale_field_stops_startup_and_preserves_file(self):
        self.source.write_text(self.source.read_text().replace("weight", "mass"))
        self.settings.write_text(SETTINGS)
        result = subprocess.run(
            [HUG, "ui", "--no-open", NAME],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("file.hug.toml [calculate_shipping.fields.weight]", result.stderr)
        self.assertEqual(self.settings.read_text(), SETTINGS)

    def test_preview_and_invalid_submission_do_not_run_writer(self):
        self.source.write_text(
            "from pathlib import Path\n"
            "def calculate_shipping(weight: float, international: bool = False):\n"
            "    Path('called').touch()\n"
            "    raise AssertionError('writer invoked')\n"
        )
        self.settings.write_text(
            SETTINGS.replace("Include packaging.", "<script>x</script>")
        )
        with server(self.root, NAME) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("&lt;script&gt;x&lt;/script&gt;", page)
            self.assertNotIn("<script>", page)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            status, _, error = request(
                host,
                {"_hug_csrf": token, "weight": "invalid"},
                Cookie=cookie.split(";")[0],
            )
            self.assertEqual(status, 400)
            self.assertIn("Weight (kg)", error)
            described = re.search(
                r'id="hug-field-weight"[^>]+aria-describedby="([^"]+)"', error
            )[1]
            self.assertCountEqual(
                described.split(), ["hug-field-weight-error", "hug-field-weight-hint"]
            )
            self.assertFalse((self.root / "called").exists())

    def test_reopen_and_remove_without_contract_changes(self):
        def command(*args, code=0):
            result = subprocess.run(
                [HUG, "run", NAME, *args],
                check=False,
                cwd=self.root,
                capture_output=True,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                timeout=10,
            )
            self.assertEqual(result.returncode, code, result.stderr)
            return result

        def contract():
            signature = inspect.signature(runpy.run_path(str(self.source))[NAME])
            cli = command("10", "--international")
            help_text = command("--help").stdout
            self.assertIn(b"--international", help_text)
            invalid = command("heavy", code=2)
            self.assertFalse(invalid.stdout)
            self.assertIn(b"weight", invalid.stderr)
            with server(self.root, NAME, api=True) as host:
                schema = api_request(host, "/openapi.json")
                quote = api_request(host, "/calculate-shipping", '{"weight":10}')
            self.assertEqual(schema[0], 200)
            self.assertEqual(quote, (200, b"12.5"))
            self.assertEqual(cli.stdout.strip(), b"45.0")
            return signature, cli.stdout, help_text, invalid.stderr, schema, quote

        def preview():
            with server(self.root, NAME) as host:
                status, _, page = request(host)
                self.assertEqual(status, 200)
                return re.sub(r'name="_hug_csrf" value="[^"]+"', "", page)

        before = contract()
        original = preview()
        self.settings.write_text(SETTINGS)
        edited = preview()
        self.assertLess(
            edited.index('name="international"'), edited.index('name="weight"')
        )
        self.assertIn("Weight (kg)", edited)
        self.assertIn("Include packaging.", edited)
        self.assertIn('aria-describedby="hug-field-weight-hint"', edited)
        self.assertIn('id="hug-field-weight-hint"', edited)
        self.assertIn(">Get quote</button>", edited)
        self.assertEqual(preview(), edited)
        self.assertEqual(contract(), before)
        self.settings.unlink()
        self.assertEqual(preview(), original)
        self.assertEqual(contract(), before)
        self.assertEqual(self.source.read_bytes(), FIXTURE.read_bytes())

    def test_custom_result_text_is_escaped_and_only_appears_on_success(self):
        self.settings.write_text(
            '[calculate_shipping]\ntitle = "A & B"\nresult_label = "Quote <USD>"\n'
            'result_hint = "Estimate <only>."\n'
        )
        with server(self.root, NAME) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("<title>A &amp; B</title>", page)
            self.assertIn("<h1>A &amp; B</h1>", page)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            self.assertNotIn("Estimate", page)
            for value, expected in [("10", 200), ("bad", 400)]:
                status, _, result = request(
                    host,
                    {"weight": value, "_hug_csrf": token},
                    Cookie=cookie.split(";")[0],
                )
                self.assertEqual(status, expected)
                self.assertEqual("Quote &lt;USD&gt;" in result, status == 200)
                self.assertEqual("Estimate &lt;only&gt;." in result, status == 200)
                self.assertNotIn("<only>", result)
