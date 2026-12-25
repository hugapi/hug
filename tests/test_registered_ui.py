"""Promote an ordinary function to two differently labelled authored forms."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hug
from test_runtime import FIXTURE, HUG, request, server


class RegisteredUI(unittest.TestCase):
    def test_labels_are_local_and_survive_submissions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copy(FIXTURE, root / "file.py")
            original = (root / "file.py").read_bytes()
            (root / "file.hug.toml").write_text(
                '[calculate_shipping]\nbutton = "Temporary"'
            )
            guide = (FIXTURE.parents[2] / "docs/presentation.md").read_text(
                encoding="utf-8"
            )
            source = guide.split("```python\n")[1].split("```")[0]
            (root / "app.py").write_text(
                source
                + """
hug.ui("/second", title="<b>Second</b>")(calculate_shipping)
hug.ui("/third", button="A & B")(calculate_shipping)
"""
            )
            output = subprocess.run(
                [HUG, "inspect", "--runtime", "app.py"],
                check=True,
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout
            self.assertIn("Title: Shipping estimate", output)
            self.assertIn("Button: Get quote", output)
            with server(root, "app.py", dev=True) as host:
                status, cookie, html = request(host, path="/shipping")
                self.assertEqual(status, 200)
                self.assertNotIn("Temporary", html)
                self.assertIn("<h1>Shipping estimate</h1>", html)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
                for value, expected in [("bad", 400), ("10", 200)]:
                    status, _, page = request(
                        host,
                        {"weight": value, "_hug_csrf": token},
                        path="/shipping",
                        Cookie=cookie.split(";")[0],
                    )
                    self.assertEqual(status, expected)
                    self.assertIn(">Get quote</button>", page)
                    self.assertIn("Shipping estimate · hug</title>", page)
                self.assertIn(">12.5</pre>", page)
                second = request(host, path="/second")[2]
                self.assertIn("&lt;b&gt;Second&lt;/b&gt;", second)
                self.assertIn(">Calculate Shipping</button>", second)
                third = request(host, path="/third")[2]
                self.assertIn("<h1>Calculate Shipping</h1>", third)
                self.assertIn(">A &amp; B</button>", third)
            self.assertEqual((root / "file.py").read_bytes(), original)

    def test_reject_invalid_copy(self):
        for field in ("button", "title"):
            for invalid in ("", "  ", "a\nb", True, 1, ["text"]):
                with self.assertRaisesRegex(ValueError, field):
                    hug.ui("/", **{field: invalid})
