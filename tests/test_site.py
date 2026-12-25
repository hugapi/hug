"""Review this checkout's exported handbook with the installed release wheel."""

import html
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]


class SiteTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="hug docs "))
        self.root = Path(directory)
        self.site = self.root / "offline manual"
        subprocess.run(
            [HUG, "docs", ".", "--build", self.site], cwd=ROOT, check=True, timeout=30
        )

    def check_site(self, error=None):
        result = subprocess.run(
            [sys.executable, "-IB", ROOT / "tools/check_docs.py", self.site],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if error is None:
            self.assertEqual(result.returncode, 0, result)
            self.assertIn("search offline", result.stdout)
        else:
            self.assertEqual(result.returncode, 1, result)
            self.assertIn(error, result.stderr)

    def test_bundled_guides_and_proxy_rehearsal(self):
        self.check_site()
        home = (self.site / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("github.com/hugapi/hug/blob/codex/hug-3/docs/", home)
        main = home.partition("<main ")[2]
        for guide in (
            "fixtures",
            "profile",
            "enums",
            "presentation",
            "temporal",
            "runtime-diff",
            "proxy",
        ):
            self.assertIn(f'href="docs/{guide}/index.html"', main)
        proxy = (self.site / "docs/proxy/index.html").read_text(encoding="utf-8")
        article = proxy.partition("<main ")[2]
        self.assertIn('href="../../docs/lifespan/index.html"', article)
        self.assertIn("python -IB tools/check_proxy.py", article)
        self.assertTrue((ROOT / "tools/check_proxy.py").is_file())
        self.assertIn(
            "hug start examples/timer/timer.py --origin https://localhost:8443", article
        )

    def code(self, guide, language="python"):
        page = self.site / "docs" / guide / "index.html"
        blocks = re.findall(
            rf'<code class="language-{language}">(.*?)</code>',
            page.read_text(encoding="utf-8"),
            re.DOTALL,
        )
        return [html.unescape(block) for block in blocks]

    def run_example(self, source, arguments):
        project = self.root / "empty project"
        project.mkdir(exist_ok=True)
        (project / "file.py").write_text(source, encoding="utf-8")
        return subprocess.check_output(
            [HUG, "run", *shlex.split(arguments)],
            cwd=project,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            timeout=15,
        ).strip()

    def test_first_steps_from_rendered_code(self):
        first, express = self.code("1.-first-steps")
        quote = "calculate_shipping 10"
        self.assertEqual(self.run_example(first, quote), "12.5")
        international = quote + " --international"
        self.assertEqual(self.run_example(first, international), "45.0")
        self.assertEqual(self.run_example(express, international), "45.0")
        self.assertEqual(
            self.run_example(express, international + " --speed express"), "53.0"
        )

    def test_typed_guide_defaults_from_rendered_code(self):
        for name, arguments, expected in [
            ("enums", "quote", "350"),
            ("enums", "quote --speed next-day", "950"),
            ("nullable", "quote --discount 0", "950"),
            ("nullable", "quote --discount 0 --null-gift-wrap", "Check gift wrap"),
            ("temporal", "pickup 2028-02-29", "2028-02-29T09:30:00.000"),
            ("temporal", "pickup 2028-02-29 --at 14:15", "2028-02-29T14:15:00.000"),
        ]:
            with self.subTest(name=name, arguments=arguments):
                self.assertEqual(
                    self.run_example(self.code(name)[0], arguments), expected
                )

    def test_diagnoses_damaged_exports(self):
        home = self.site / "index.html"
        original = home.read_text(encoding="utf-8")
        for markup, error in (
            ('<a href="docs/proxy/index.html#unknown">Proxy</a>', "missing anchor"),
            ('<a href="../other/index.html">Guide</a>', "missing destination"),
            ('<img src="https://example.invalid/logo.png">', "offline relative URL"),
            ('<p id="hug-content"></p>', "duplicate id"),
        ):
            with self.subTest(markup=markup):
                home.write_text(original + markup, encoding="utf-8")
                self.check_site(error)
        home.write_text(original, encoding="utf-8")
        index = self.site / "_hug/index.js"
        index.write_text("window.hugIndex = [];", encoding="utf-8")
        self.check_site("differs from")
        (self.site / "_hug/theme.css").unlink()
        self.check_site("theme.css")
