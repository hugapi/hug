"""Dotted project selections keep their local meaning across transports."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server


class DottedService(unittest.TestCase):
    def test_dotted_module_and_package(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "shop").mkdir()
        (root / "shop/__init__.py").touch()
        for stem in ("solo", "shop.calc"):
            with self.subTest(stem=stem):
                root.joinpath(*stem.split(".")).with_suffix(".py").write_text(
                    "def double(n: int) -> int: return 2 * n\n"
                )
                target = stem + ".double"
                with server(root, target, api=True) as host:
                    self.assertEqual(
                        api_request(host, "/double", '{"n":4}'), (200, b"8")
                    )
                for command, flags, hint in (
                    ("mcp", [], ".py:"),
                    ("serve", ["--expose-library"], "shadows"),
                    ("mcp", ["--trust-library", "--expose-library"], "shadows"),
                ):
                    result = subprocess.run(
                        [HUG, command, target, *flags],
                        cwd=root,
                        env=dict(os.environ, HUG_PYTHON=sys.executable),
                        input="",
                        text=True,
                        capture_output=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(hint, result.stderr)
