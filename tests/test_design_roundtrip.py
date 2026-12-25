"""Read-only presentation rehearsals using disposable copies of real examples."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from test_preview import PREVIEW, offline, preview
from test_runtime import HUG, api_request, request, server

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "research/authoring"


class LayoutRehearsal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hug authoring ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def command(self, *command, static=False, expected=0):
        process = subprocess.run(
            command,
            cwd=self.root,
            env=offline() if static else dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(process.returncode, expected, process)
        return process.stderr if expected else process.stdout

    def inspect(self, target):
        return json.loads(
            self.command(
                HUG, "inspect", target, "--presentation", "--json", static=True
            )
        )["presentation"]

    def contract(self, target):
        # The real examples are trusted. Never invoke a writer during a rehearsal.
        file, function = target.split(":")
        signature = self.command(
            sys.executable,
            "-IB",
            "-c",
            "import inspect,sys,importlib; sys.path.insert(0, '.'); "
            "print(inspect.signature(getattr(importlib.import_module(sys.argv[1]),sys.argv[2])))",
            Path(file).stem,
            function,
        )
        help_text = self.command(HUG, "run", target, "--help")
        with server(self.root, target, api=True) as host:
            status, schema = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
        return signature, help_text, json.loads(schema)

    def live(self, target):
        with server(self.root, target) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            return re.sub(r'name="_hug_csrf" value="[^"]+"', "", page)

    def exercise(self, folder, target, fixture, control):
        for source in (ROOT / "examples" / folder).glob("*.py"):
            shutil.copy(source, self.root)
        file, function = target.split(":")
        path = (self.root / file).with_suffix(".hug.toml")
        settings = (SETTINGS / fixture).read_bytes()
        overrides = tomllib.loads(settings.decode())[function]

        def snapshot():
            return {p.name: p.read_bytes() for p in self.root.iterdir()}

        before = snapshot()
        inferred = self.inspect(target)
        original = self.live(target)
        contract = self.contract(target)
        with preview(self.root, *PREVIEW, target) as get:
            status, synthetic = get()
            self.assertEqual(status, 200)
            path.write_bytes(settings)
            status, edited = get()
            self.assertEqual(status, 200)
            self.assertEqual(get(method="POST")[0], 405)
            self.assertNotIn("<form", edited)
            self.assertNotIn("_hug_csrf", edited)
        with preview(self.root, *PREVIEW, target) as reopened:
            self.assertEqual(reopened(), (200, edited))
        info = self.inspect(target)
        real = self.live(target)
        for page in (real, edited):
            self.assertIn(control, page)
            self.assertIn(f">{overrides['button']}</button>", page)
            positions = [page.index(f'name="{name}"') for name in overrides["order"]]
            self.assertEqual(positions, sorted(positions))
            for name, props in overrides["fields"].items():
                for prop, copy in props.items():
                    self.assertIn(copy, page)
                    self.assertEqual(
                        info["fields"][name][prop], {"value": copy, "source": path.name}
                    )
                    if prop == "hint":
                        self.assertIn(f'aria-describedby="hug-field-{name}-hint"', page)
        self.assertEqual(
            info["order"], {"value": overrides["order"], "source": path.name}
        )
        self.assertEqual(self.contract(target), contract)
        self.assertEqual(snapshot(), before | {path.name: settings})
        path.unlink()
        with preview(self.root, *PREVIEW, target) as restored:
            self.assertEqual(restored(), (200, synthetic))
        self.assertEqual(self.live(target), original)
        self.assertEqual(self.inspect(target), inferred)
        self.assertEqual(self.contract(target), contract)
        self.assertEqual(snapshot(), before)

    def test_express_delivery_choice(self):
        self.exercise(
            "express",
            "file.py:calculate_shipping",
            "express.hug.toml",
            '<option value="express"',
        )

    def test_spreadsheet_multiline_input(self):
        self.exercise(
            "csv_tool",
            "app.py:spreadsheet_to_csv",
            "spreadsheet.hug.toml",
            '<textarea rows="8"',
        )

    def test_board_composer_is_distinct_from_the_registered_page(self):
        self.exercise(
            "board", "board.py:create_post", "composer.hug.toml", 'type="email"'
        )
        shutil.copy(SETTINGS / "composer.hug.toml", self.root / "board.hug.toml")
        with server(self.root, "board.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertNotIn("Publish message", page)
            self.assertLess(page.index('name="email"'), page.index('name="text"'))
        self.assertFalse((self.root / "board.sqlite3").exists())

    def test_recover_from_a_stale_field_without_redisplaying_its_copy(self):
        source = self.root / "file.py"
        target = "file.py:calculate_shipping"
        original = (ROOT / "examples/express/file.py").read_text()
        source.write_text(original)
        path = source.with_suffix(".hug.toml")
        saved = (SETTINGS / "express.hug.toml").read_text()
        path.write_text(saved)
        with preview(self.root, *PREVIEW, target) as get:
            self.assertIn("Estimate delivery", get()[1])
            source.write_text(original.replace("weight", "mass"))
            message = self.command(
                HUG,
                "inspect",
                target,
                "--presentation",
                "--json",
                static=True,
                expected=2,
            )
            self.assertIn(b"file.hug.toml [calculate_shipping.fields.weight]", message)
            status, notice = get()
            self.assertEqual(status, 400)
            self.assertIn("Preview unavailable", notice)
            self.assertIn('href="/"', notice)
            self.assertNotIn("Estimate delivery", notice)
            self.assertEqual(path.read_text(), saved)
            path.write_text(
                '[calculate_shipping]\nbutton="private-example"\nbutton="other"'
            )
            self.assertEqual(get(), (400, notice))
            self.assertNotIn("private-example", notice)
            path.write_text(saved.replace("weight", "mass").replace("Weight", "Mass"))
            status, updated = get()
            self.assertEqual(status, 200)
            self.assertIn("Mass (kg)", updated)
            self.assertNotIn("Preview unavailable", updated)
            self.assertEqual(source.read_text(), original.replace("weight", "mass"))
