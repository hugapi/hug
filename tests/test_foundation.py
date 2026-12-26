"""Run each offline tutorial stage in an empty project using the installed wheel."""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hug
from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]


class Foundation(unittest.TestCase):
    def test_map_preserves_paging_and_propagates_failure(self):
        page = hug.Page([1, 2], "opaque")
        calls = []

        def project(item):
            calls.append(item)
            return item * 2

        result = page.map(project)
        self.assertEqual(result, hug.Page([2, 4], "opaque"))
        self.assertEqual(calls, [1, 2])
        with self.assertRaises(ZeroDivisionError):
            page.map(lambda x: 1 / (2 - x))
        self.assertEqual(page.items, (1, 2))
        self.assertEqual(hug.Page([]).map(project).items, ())
        self.assertEqual(calls, [1, 2])

    def test_offline_guide(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        guide = (ROOT / "docs/offline-trial.md").read_text(encoding="utf-8")
        stages = re.findall(r"```python\n(.*?)```", guide, re.DOTALL)
        self.assertEqual(len(stages), 4)
        self.assertEqual(
            stages[-1],
            (ROOT / "examples/foundation/file.py").read_text(encoding="utf-8"),
        )

        def run(*args, reject=False):
            p = subprocess.run(
                [HUG, *args],
                check=False,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(p.returncode == 0, not reject, p)
            return p.stdout + p.stderr

        for i, stage in enumerate(stages):
            (root / "file.py").write_text(stage, encoding="utf-8")
            run("check", "--strict", "file.py")
            if i == 0:
                self.assertIn("selected_text", run("inspect", "ticket", "--json"))
            if i == 1:
                self.assertIn("1.5", run("run", "hours", "90"))
            if i == 2:
                self.assertIn("PASS", run("test", "ticket", "--example", "Quarter"))
                self.assertIn(
                    "outside_bounds",
                    run("run", "ticket", "Read", "--minutes", "0", reject=True),
                )
        self.assertFalse((root / "practice.sqlite3").exists())
        run("run", "record", "Read", "--note", "Oak")
        run("run", "record", "Sketch")
        run("run", "correct", "1", "1", "15")
        self.assertIn("input_error", run("run", "correct", "1", "1", "17", reject=True))
        self.assertIn(
            "outside_bounds",
            run("run", "record", "Read", "--minutes", "0", reject=True),
        )
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                """
import runpy
recent = runpy.run_path("file.py")["recent"]
first = recent(limit=1)
second = recent(first.next_cursor, limit=1)
assert second.next_cursor is None
a, b = first.items[0], second.items[0]
assert (a["entry"], a["revision"], a["minutes"]) == (2, 1, 10)
assert (b["entry"], b["revision"], b["minutes"], b["note"]) == (1, 2, 15, "Oak")
""",
            ],
            cwd=root,
            check=True,
            timeout=10,
        )
