"""Keep the Studio release in sync with the application controls."""

import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BUILD = Path(__file__).with_name("build.py")
CONTROLS = BUILD.resolve().parents[2] / "flutter/lib/controls.dart"


class SharedControls(unittest.TestCase):
    def test_shared_sources_include_every_controls_part(self):
        sources = runpy.run_path(str(BUILD))["SHARED"]
        parts = re.findall(
            r"""^part ['"]([^'"]+)['"];""", CONTROLS.read_text(), re.MULTILINE
        )
        self.assertIn("image_proof.dart", parts)
        self.assertFalse(set(parts).difference(sources))

    def test_missing_image_part_stops_before_creating_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("controls.dart", *runpy.run_path(str(BUILD))["SHARED"]):
                if name != "image_proof.dart":
                    (root / name).touch()
            out = root / "bundle"
            result = subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    str(BUILD),
                    "--controls",
                    str(root / "controls.dart"),
                    "--out",
                    str(out),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("Missing image_proof.dart", result.stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
