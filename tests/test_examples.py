"""Executable documentation must only run explicitly selected examples."""

import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
SHIPPING = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"


class Examples(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "file.py"

    def invoke(self, name, status):
        p = subprocess.run(
            [HUG, "test", name],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )
        self.assertEqual(p.returncode, status, p)
        self.assertFalse((self.root / "unwanted").exists())
        return p

    def test_no_smoke_invocation(self):
        self.file.write_text(
            "from pathlib import Path\ndef delete(all=True): Path('unwanted').touch()\n"
        )
        p = self.invoke("delete", 2)
        self.assertIn(">>>", p.stderr)
        self.assertFalse(p.stdout)

    def test_selected_examples_only(self):
        initial = SHIPPING.read_text()
        self.file.write_text(initial)
        self.invoke("calculate_shipping", 2)
        doc = """
    >>> calculate_shipping(10)
    12.5
    >>> calculate_shipping(10, international=True)
    45.0
    """
        script = (
            initial.replace('package."""', "package.\n" + doc + '"""')
            + '''
def unrelated():
    """This must not run.

    >>> open("unwanted", "w").close()
    """
'''
        )
        self.file.write_text(script)
        p = self.invoke("calculate_shipping", 0)
        self.assertIn("2 examples, 0 failed", p.stdout)
        self.assertFalse(p.stderr)
        self.file.write_text(script.replace("45.0", "99.0"))
        p = self.invoke("calculate_shipping", 1)
        self.assertIn("1 failed", p.stdout)
        self.assertIn("99.0", p.stderr)
        self.assertIn("45.0", p.stderr)
