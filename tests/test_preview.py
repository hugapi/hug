"""Native documentation and synthetic UI previews against the installed CLI."""

import json
import os
import subprocess
import sysconfig
import tempfile
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import hug

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")


def offline():
    return dict(os.environ, HUG_PYTHON="missing", PATH="")


@contextmanager
def preview(root, *args):
    with subprocess.Popen(
        [HUG, *args],
        cwd=root,
        env=offline(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            lines = []
            reader = Thread(
                target=lambda: lines.append(child.stdout.readline()), daemon=True
            )
            reader.start()
            reader.join(10)
            if not lines or not lines[0].startswith("http://127.0.0.1:"):
                raise RuntimeError(
                    child.stderr.read() if child.poll() is not None else "No URL"
                )
            host = urlsplit(lines[0].strip()).netloc

            def request(path="/", *, method="GET", **headers):
                conn = HTTPConnection(host, timeout=5)
                try:
                    conn.request(method, path, headers=headers)
                    response = conn.getresponse()
                    return response.status, response.read().decode()
                finally:
                    conn.close()

            yield request
        finally:
            if child.poll() is None:
                child.terminate()
            child.communicate(timeout=5)


class ProjectDocs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "file.py"
        self.source.write_text(
            "raise RuntimeError('never import')\n"
            "def quote(weight: int): return weight\n"
        )
        (self.root / "README.md").write_text(
            "# Shipping\nWeigh the package in kilograms.\n"
        )

    def test_python_uses_same_exporter(self):
        site = hug.docs.build(self.root, output=self.root / "api")
        subprocess.run(
            [HUG, "docs", ".", "--build", "cli"],
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=10,
        )

        def snapshot(root):
            return {
                p.relative_to(root): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file()
            }

        self.assertEqual(snapshot(site), snapshot(self.root / "cli"))
        self.assertIn("kilograms", (site / "index.html").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "already exists"):
            hug.docs.build(self.root, output=site)

    def test_preview_keeps_last_good_page(self):
        with preview(self.root, "docs", ".", "--no-open") as get:
            reference = "/reference/file/quote/"
            self.assertIn("weight", get(reference)[1])
            self.assertEqual(get("/file.py")[0], 404)
            self.assertEqual(get("/", Host="example.org")[0], 403)
            self.assertEqual(get("/_hug/search.js")[0], 200)
            self.source.write_text("def quote(\n")
            status, page = get(reference)
            self.assertEqual(status, 200)
            self.assertIn("weight", page)
            self.assertIn('id="hug-stale"', page)
            self.source.write_text("def quote(grams: int): return grams\n")
            page = get(reference)[1]
            self.assertIn("grams", page)
            self.assertNotIn('id="hug-stale"', page)


TARGET = "calculate_shipping"
PREVIEW = ("ui", "--preview", "--no-open")
SOURCE = '''from pathlib import Path
Path("imported").touch()

def calculate_shipping(weight: float, international: bool = False, _actor: str = "private-canary"):
    """Price a parcel."""
    Path("called").touch()
    raise RuntimeError("The preview must never invoke a writer.")
'''
SETTINGS = """[calculate_shipping]
button = "Get quote"
order = ["international", "weight"]
[calculate_shipping.fields.weight]
label = "Weight (kg)"
hint = "Include packaging."
"""


class SyntheticPreview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hug preview ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE)
        self.settings = self.root / "file.hug.toml"

    def tearDown(self):
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / "called").exists())

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def cli(self, *args, success=True):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=offline(),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result)
        self.assertNotIn("private-canary", result.stderr + result.stdout)
        return result.stdout if success else result.stderr

    def test_local_literal_alias_tracks_source_without_an_interpreter(self):
        source = """from typing import Literal
open("imported", "w").close()
Tool = Literal["Bike pump", "Fruit picker", "Tile cutter"]
def lend(tool: Tool, slip: int):
    open("called", "w").close()
"""
        self.source.write_text(source)
        with preview(self.root, *PREVIEW, "lend") as request:
            for item in ("Tile cutter", "Paint roller"):
                self.source.write_text(source.replace("Tile cutter", item))
                fields = json.loads(self.cli("inspect", "lend", "--json"))["fields"]
                self.assertEqual(fields[0]["control"], "select")
                self.assertEqual(
                    fields[0]["choices"], ["Bike pump", "Fruit picker", item]
                )
                self.assertEqual(fields[1]["control"], "number")
                status, page = request()
                self.assertEqual(status, 200)
                self.assertIn("<select", page)
                self.assertNotIn("<form", page)
                for option in fields[0]["choices"]:
                    self.assertIn(f">{option}</option>", page)
            self.source.write_text(source + "if flag: Tool = other\n")
            status, page = request()
            self.assertEqual(status, 400)
            self.assertNotIn("Bike pump", page)

    def test_read_only_example_with_no_python_or_submit_path(self):
        before = self.snapshot()
        with preview(self.root, *PREVIEW, TARGET) as request:
            status, page = request()
            self.assertEqual(status, 200)
            self.assertIn("Preview only", page)
            self.assertIn("Example result", page)
            self.assertIn("Weight", page)
            self.assertRegex(page, r'<input (?=[^>]*name="weight")[^>]*value="10"')
            self.assertIn('<button type="button" disabled>', page)
            for forbidden in (
                "<form",
                'type="submit"',
                "formaction=",
                "_hug_csrf",
                "_actor",
                "private-canary",
            ):
                self.assertNotIn(forbidden, page)
            self.assertEqual(request(Host="example.org")[0], 403)
            self.assertEqual(request(Origin="https://example.org")[0], 403)
            self.assertEqual(request(method="POST")[0], 405)
        self.assertEqual(self.snapshot(), before)

    def test_next_get_reflects_saved_files_and_recovers_after_invalid_settings(self):
        with preview(self.root, *PREVIEW, TARGET) as request:
            self.assertIn("Weight", request()[1])
            self.settings.write_text(SETTINGS)
            before = self.snapshot()
            status, page = request()
            self.assertEqual(status, 200)
            self.assertLess(page.index("International"), page.index("Weight (kg)"))
            self.assertIn("Include packaging.", page)
            self.assertIn("Get quote", page)
            self.assertEqual(self.snapshot(), before)
            self.source.write_text(SOURCE.replace("weight", "mass"))
            self.assertEqual(request()[0], 400)
            self.settings.write_text(
                '[calculate_shipping]\nfields._actor.label = "private-canary"'
            )
            before = self.snapshot()
            status, body = request()
            self.assertEqual(status, 400)
            self.assertNotIn("private-canary", body)
            self.assertEqual(self.snapshot(), before)
            self.settings.write_text(
                SETTINGS.replace("weight", "mass").replace("Weight", "Mass")
            )
            status, page = request()
            self.assertEqual(status, 200)
            self.assertIn("Mass (kg)", page)
            self.settings.unlink()
            page = request()[1]
            self.assertIn("Mass", page)
            self.assertNotIn("Mass (kg)", page)

    def test_inspection_traces_each_property_to_its_source(self):
        def inspect_json():
            return json.loads(self.cli("inspect", TARGET, "--presentation", "--json"))[
                "presentation"
            ]

        initial = inspect_json()
        self.assertEqual(
            initial["button"], {"value": "Calculate Shipping", "source": "inferred"}
        )
        self.assertEqual(
            initial["order"],
            {"value": ["weight", "international"], "source": "inferred"},
        )
        self.assertEqual(
            initial["fields"]["weight"]["label"],
            {"value": "Weight", "source": "inferred"},
        )
        self.assertEqual(
            initial["fields"]["weight"]["hint"], {"value": None, "source": "inferred"}
        )
        self.settings.write_text(SETTINGS)
        before = self.snapshot()
        actual = inspect_json()
        for prop, value in [
            (actual["button"], "Get quote"),
            (actual["order"], ["international", "weight"]),
            (actual["fields"]["weight"]["label"], "Weight (kg)"),
            (actual["fields"]["weight"]["hint"], "Include packaging."),
        ]:
            self.assertEqual(prop, {"value": value, "source": "file.hug.toml"})
        self.assertEqual(
            actual["fields"]["international"], initial["fields"]["international"]
        )
        human = self.cli("inspect", TARGET, "--presentation")
        for term in (
            "Get quote",
            "Weight (kg)",
            "Include packaging.",
            "file.hug.toml",
            "inferred",
        ):
            self.assertIn(term, human)
        self.assertEqual(self.snapshot(), before)

    def test_preview_refuses_private_targets_and_unresolved_types(self):
        for target, source, reason in [
            ("file.py:_hidden", SOURCE.replace(TARGET, "_hidden"), "private"),
            (TARGET, SOURCE.replace("weight: float", "weight: Unknown"), "unresolved"),
        ]:
            with self.subTest(target=target):
                self.source.write_text(source)
                diagnostic = self.cli(*PREVIEW, target, success=False)
                self.assertIn(reason, diagnostic.lower())
