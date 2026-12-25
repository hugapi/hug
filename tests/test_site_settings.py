"""Installed worker checks for module-scoped presentation on composed pages."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, request, server

PAGES = """
@hug.page("/")
def home():
    return hug.heading("Welcome")

@hug.page("/archive")
def archive():
    return hug.heading("Earlier entries")

@hug.page("/unlisted")
def unlisted():
    return hug.heading("Another page")

@hug.ui("/utility")
def utility(text: str):
    return text

@hug.get("/api")
def data():
    return "data"
"""


class SiteSettingsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"

    def configure(self, settings):
        self.app.write_text(f"import hug\n{settings}\n{PAGES}", encoding="utf-8")

    def test_only_explicit_links_and_only_on_composed_pages(self):
        self.configure(
            "hug.site(navigation=[('Home', '/'), ('A & <B>', '/archive')], "
            "accent='#245c90', font='serif-headings', spacing='spacious')"
        )
        with server(self.root, "app.py", dev=True) as host:
            for path in ("/", "/archive", "/unlisted"):
                with self.subTest(path=path):
                    status, _, page = request(host, path=path)
                    self.assertEqual(status, 200, page)
                    self.assertIn("#245c90", page)
                    self.assertIn('aria-label="Main"', page)
                    self.assertIn("A &amp; &lt;B&gt;", page)
                    self.assertNotIn("<B>", page)
                    self.assertEqual(
                        page.count('aria-current="page"'), int(path != "/unlisted")
                    )
                    self.assertEqual(
                        [link.split('"')[0] for link in page.split('<a href="')[1:]],
                        ["/", "/archive"],
                    )
            for path in ("/utility", "/api"):
                status, _, page = request(host, path=path)
                self.assertEqual(status, 200, page)
                self.assertNotIn('aria-label="Main"', page)
                self.assertNotIn("#245c90", page)

    def test_theme_only_does_not_infer_navigation(self):
        self.configure("hug.site(accent='#245c90')")
        with server(self.root, "app.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200, page)
            self.assertIn("#245c90", page)
            self.assertNotIn("<nav", page)

    def test_imported_site_is_scoped_to_its_own_application(self):
        (self.root / "library.py").write_text(
            "import hug\nhug.site(accent='#245c90', navigation=[('Library', '/')])"
            + PAGES,
            encoding="utf-8",
        )
        self.configure("import library")
        with server(self.root, "app.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200, page)
            self.assertNotIn("#245c90", page)
            self.assertNotIn("<nav", page)

    def assert_invalid(self, message):
        result = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py"],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=10,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr.lower())

    def test_site_requires_a_composed_page(self):
        self.app.write_text(
            "import hug\nhug.site(font='mono')\n"
            "@hug.ui('/utility')\ndef utility(text: str): return text\n"
        )
        self.assert_invalid("composed page")

    def test_links_cannot_target_template_routes(self):
        self.configure(
            "hug.site(navigation=[('Blog', '/blog')])\n"
            "@hug.page('/blog', template='blog.html')\ndef blog(): return {}\n"
        )
        self.assert_invalid("composed page")

    def test_duplicate_site_declarations(self):
        self.configure("hug.site()\nhug.site(font='mono')")
        self.assert_invalid("once")

    def test_settings_rejected_before_serving(self):
        for settings, message in (
            ("navigation=[('API', '/api')]", "page"),
            ("navigation=[('UI', '/utility')]", "page"),
            ("navigation=[('Unknown', '/missing')]", "page"),
            ("navigation=[('External', '//other.example')]", "page"),
            ("navigation=[('Home', '/'), ('Archive', '/')]", "distinct"),
            ("navigation=[('Home', '/'), ('Home', '/archive')]", "distinct"),
            ("navigation=[('  ', '/')]", "navigation"),
            (
                "navigation=[('Public Report', '/'), ('Public  Report', '/archive')]",
                "distinct",
            ),
            ("navigation=[('\u200b', '/')]", "navigation"),
            ("navigation=[('Home\u202e', '/')]", "navigation"),
            ("navigation=['Home']", "navigation"),
            ("navigation=[('Home', 1)]", "navigation"),
            ("accent='#ffffff'", "darker"),
            # Contrast against white alone would allow this gray.
            ("accent='#757575'", "darker"),
            ("accent='#333333;background:red'", "accent"),
            ("font='cursive'", "font"),
            ("spacing='negative'", "spacing"),
        ):
            with self.subTest(settings=settings):
                self.configure(f"hug.site({settings})")
                self.assert_invalid(message)

    def test_invalid_site_fails_runtime_checks_without_dumping_private_values(self):
        self.configure("hug.site(navigation=[('Private draft', '/unknown')])")
        for command in ("check", "inspect"):
            result = subprocess.run(
                [HUG, command, "--runtime", "app.py", "--json"],
                check=False,
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                timeout=10,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Private draft", result.stdout + result.stderr)
            if command == "check":
                self.assertIn("HUG-SITE-001", result.stdout)
