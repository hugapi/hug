"""Keep and correct a fictional workshop history with the installed wheel."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_lsp import HUG

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/workshop"


class Workshop(unittest.TestCase):
    def test_restart_upgrade_and_category_change(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        script = root / "file.py"

        def run(*args):
            result = subprocess.run(
                [HUG, *args],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result)
            return result.stdout

        for stage in (
            "label",
            "typed",
            "bounded",
            "remember",
            "history",
            "journal",
            "shared",
            "quick",
        ):
            shutil.copy(EXAMPLES / stage / "file.py", script)
            run("check", "--strict", "file.py")
            run("inspect", "file.py", "--json")
            self.assertEqual(list(root.iterdir()), [script])
        shutil.copy(EXAMPLES / "remember/file.py", script)
        self.assertIn(
            "Saved entry 1",
            run("run", "record", "Sand", "--quantity", "2", "--note", "Birch"),
        )
        script.write_text(
            (EXAMPLES / "journal/file.py")
            .read_text(encoding="utf-8")
            .replace('"Paint"', '"Paint", "Polish"'),
            encoding="utf-8",
        )
        run("run", "record", "Polish")
        run("run", "correct", "1", "1", "4")
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                """
import runpy
data=runpy.run_path("file.py")
rows = data["entries"].snapshots().items
assert [(r.id,r.revision,r.record.task,r.record.quantity,r.record.note) for r in rows] == [
 (2,1,'Polish',1,''), (1,2,'Sand',4,'Birch')]
assert all(r.record.recorded.utcoffset().total_seconds()==0 for r in rows)
""",
            ],
            cwd=root,
            timeout=10,
            check=True,
        )
