"""Exercise the source archive checks without a compiler or build backend."""

import runpy
import tarfile
import tempfile
import unittest
from pathlib import Path

VERIFY = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools/check_wheel.py")
)["verify_sdist"]


class SourceExercises(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = self.root / "hug-3.0.0a2.tar.gz"
        self.files = [
            "tools/check_docs.py",
            "tools/check_proxy.py",
            "research/authoring/demo.hug.toml",
            "research/usability/score.py",
        ]
        for name in self.files:
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"original")

    def build(self, omit=None):
        with tarfile.open(self.archive, "w:gz") as bundle:
            for name in self.files:
                if name != omit:
                    bundle.add(self.root / name, f"hug-3.0.0a2/{name}")

    def test_missing_guide_tools_and_study_inputs(self):
        for name in self.files:
            self.build(omit=name)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                VERIFY(self.archive, self.root)

    def test_check_local_copy_against_archive(self):
        self.build()
        VERIFY(self.archive, self.root)
        (self.root / self.files[0]).write_bytes(b"updated")
        with self.assertRaisesRegex(ValueError, "differs"):
            VERIFY(self.archive, self.root)
