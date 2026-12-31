"""Run every Python example in the MCP application guide."""

import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

GUIDE = Path(__file__).parents[1] / "docs" / "mcp-apps.md"


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install the MCP extra")
class Guide(unittest.TestCase):
    def test_examples_run_on_their_own(self):
        blocks = re.findall(
            r"^```python\n(.*?)^```", GUIDE.read_text(), re.MULTILINE | re.DOTALL
        )
        self.assertGreater(len(blocks), 5)

        def run(block):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "example.py"
                path.write_text(block)
                # Stdio servers stop as soon as their input closes.
                return subprocess.run(
                    [sys.executable, "-I", "-B", str(path)],
                    check=False,
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    timeout=60,
                )

        with ThreadPoolExecutor(4) as pool:
            for block, done in zip(blocks, pool.map(run, blocks), strict=True):
                with self.subTest(block=block.strip().splitlines()[-1]):
                    self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
