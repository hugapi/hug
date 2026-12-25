"""The optional templates extra, exercised through the installed dev server."""

import importlib.util
import shutil
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import FIXTURE, request, server


@unittest.skipUnless(importlib.util.find_spec("jinja2"), "install hug[templates]")
class BlogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hug journal ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = self.root / "journal"
        shutil.copytree(FIXTURE.parents[1] / "blog", self.app)

    def start(self):
        # Launch outside the app directory. Templates and assets belong to
        # the module, even when a namesake is present in the working directory.
        (self.root / "templates").mkdir()
        (self.root / "templates/home.html").write_text("wrong module", encoding="utf-8")
        return self.enterContext(server(self.root, "journal/blog.py", dev=True))

    def test_shared_layout_and_module_relative_assets(self):
        host = self.start()
        conn = HTTPConnection(host, timeout=5)
        self.addCleanup(conn.close)
        for path, mime in (
            ("/", "text/html"),
            ("/about", "text/html"),
            ("/assets/site.css", "text/css"),
        ):
            conn.request("GET", path)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), mime)
            self.assertEqual(response.headers.get_content_charset(), "utf-8")
            body = response.read().decode()
            if mime == "text/css":
                self.assertIn(".inlet", body)
                continue
            self.assertIn('href="/assets/site.css"', body)
            self.assertIn('href="/about"', body)
            self.assertIn('href="/"', body)
            self.assertEqual(body.count('aria-current="page"'), 1)
            if path == "/":
                self.assertEqual(body.count("<article "), 3)
                self.assertLess(body.index("2026-04-22"), body.index("2026-04-08"))
            else:
                self.assertIn("About the journal", body)
                self.assertIn("2026", body)
        self.assertEqual(request(host, {})[0], 405)
        for unavailable in ("/blog.py", "/templates/home.html", "/assets/missing.css"):
            self.assertEqual(request(host, path=unavailable)[0], 404)

    def test_escape_title_and_filter_private_data_before_rendering(self):
        script = self.app / "blog.py"
        source = script.read_text(encoding="utf-8")
        source = source.replace("Notes from the inlet", "<em>test</em>")
        source = source.replace(
            "    text: str", '    text: str\n    _editor: str = "red-canary"'
        )
        script.write_text(source, encoding="utf-8")
        home = self.app / "templates/home.html"
        home.write_text(
            home.read_text(encoding="utf-8").replace(
                "{{ entry.text }}",
                '{{ entry.text }} {{ entry._editor | default("private") }}',
            ),
            encoding="utf-8",
        )
        status, _, body = request(self.start())
        self.assertEqual(status, 200)
        self.assertIn("<h1>&lt;em&gt;test&lt;/em&gt;</h1>", body)
        self.assertNotIn("<em>test</em>", body)
        self.assertNotIn("red-canary", body)
        self.assertIn("private", body)

    def test_undefined_data_is_a_safe_failure_and_local_edits_take_effect(self):
        base = self.app / "templates/base.html"
        original = base.read_text(encoding="utf-8")
        base.write_text(
            original.replace("Low Tide", "{{ missing_title }}"), encoding="utf-8"
        )
        host = self.start()
        status, _, body = request(host)
        self.assertEqual(status, 500)
        self.assertNotIn("missing_title", body)
        self.assertNotIn(str(self.root), body)
        base.write_text(original.replace("Low Tide", "High Tide"), encoding="utf-8")
        for path in ("/", "/about"):
            status, _, body = request(host, path=path)
            self.assertEqual(status, 200)
            self.assertIn("High Tide", body)
