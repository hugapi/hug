"""Review this checkout's exported handbook with the installed release wheel."""

import html
import os
import re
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

    def test_first_steps_from_rendered_code(self):
        guide = self.site / "docs/1.-first-steps/index.html"
        source = re.search(
            r'<code class="language-python">(.*?)</code>',
            guide.read_text(encoding="utf-8"),
            re.DOTALL,
        )
        self.assertIsNotNone(source)
        project = self.root / "empty project"
        project.mkdir()
        (project / "file.py").write_text(html.unescape(source[1]), encoding="utf-8")
        for args, expected in [([], "12.5"), (["--international"], "45.0")]:
            result = subprocess.run(
                [HUG, "run", "calculate_shipping", "10", *args],
                cwd=project,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                capture_output=True,
                timeout=15,
                check=True,
            )
            self.assertEqual(result.stdout.strip(), expected)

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
