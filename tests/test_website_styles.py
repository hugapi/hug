"""Exercise reserved HTML settings alongside other installed presentation tools."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, request, server

PAGES = """
import hug


def double(value: int):
    return value * 2


@hug.page("/")
def home():
    return hug.column(hug.heading("Welcome"), hug.text("One number"), hug.form(double))


@hug.ui("/utility")
def lookup(term: str):
    return term
"""

STYLE = """
[_html]
version = 1
css = 'h1 {color: #245c90; font-family: serif} .column {gap: 2rem}'

[double]
button = "Run calculation"
"""


class WebsiteStyles(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.app.write_text(PAGES + "\nhug.site()\n")
        self.settings = self.root / "app.hug.toml"
        self.settings.write_text(STYLE)

    def test_only_declared_composed_sites_read_website_rules(self):
        with server(self.root, "app.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn(
                ".hug.composed main h1{color:#245c90;font-family:serif;}", page
            )
            self.assertIn(".hug.composed main .column{gap:2rem;}", page)
            status, _, other = request(host, path="/utility")
            self.assertEqual(status, 200)
            self.assertNotIn("#245c90", other)
        self.app.write_text(PAGES)
        with server(self.root, "app.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertNotIn("#245c90", page)

    def test_unrelated_static_presentation_does_not_execute_or_apply_site_css(self):
        self.app.write_text("raise AssertionError('unexpected import')\n" + PAGES)
        output = subprocess.check_output(
            [HUG, "inspect", "app.py:double", "--presentation", "--json"],
            cwd=self.root,
            text=True,
        )
        self.assertIn("Run calculation", output)
        self.assertNotIn("#245c90", output)

    def test_unsafe_site_rule_never_starts_or_prints_its_source(self):
        self.settings.write_text(
            STYLE.replace("font-family: serif", "background: url(/private-canary)")
        )
        result = subprocess.run(
            [HUG, "web", "--html", "--no-open", "app.py"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("127.0.0.1", result.stdout)
        self.assertNotIn("private-canary", result.stderr)
        self.assertIn("URLs", result.stderr)
