"""Compose the native tutorial, maintain it through ten requests and repair two copies."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import native_board
from board_fixture import LAYOUT, POSTS, START, STEPS, TABLE
from layout_edits import edit
from native_maintenance_edits import Edits
from native_maintenance_repair import Repair
from test_runtime import HUG, SUFFIX, environment, source_argument


class Maintenance(Edits, Repair, unittest.TestCase):
    setUpClass = classmethod(native_board.Board.setUpClass.__func__)
    native = native_board.Board.native
    new_page = native_board.Board.new_page
    wait = native_board.Board.wait
    compose = native_board.Board.compose

    def project(self, files):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for name, data in files.items():
            (root / name).write_bytes(data)
        return root

    def open_page(self, root):
        return self.native(
            "--source", source_argument(root / "app.py"), "--function", "home"
        )

    def checkpoint(self, root, files, step):
        for name, data in files.items():
            (root / name).write_bytes(data)
        completed = subprocess.run(
            [
                os.environ["HUG_STUDIO_BROWSER_PYTHON"],
                "-IB",
                HERE / "native_maintenance_web.py",
                root,
                str(step),
            ],
            capture_output=True,
            timeout=75,
            check=False,
        )
        self.assertEqual(
            completed.returncode, 0, completed.stderr.decode(errors="replace")
        )
        observed = json.loads(completed.stdout)
        self.assertEqual(observed["step"], str(step))
        self.assertEqual(
            observed["count"], 21 + TABLE.index(step) if step in TABLE else 1
        )
        self.assertEqual(observed["peer"], {6: "poll", 10: "manual"}.get(step))
        self.assertEqual({p.name: p.read_bytes() for p in root.glob("*.py")}, files)
        self.desktop_checkpoint(root, files, step, observed["count"])
        print(
            json.dumps(observed | {"native_count": observed["count"] + 1}), flush=True
        )

    def desktop_checkpoint(self, root, files, step, count):
        # Fork the verified web checkpoint so native writes cannot seed the
        # next browser case. The observer runs only in this disposable copy.
        live = self.project(files)
        with (
            closing(sqlite3.connect(root / "board.sqlite3")) as source,
            closing(sqlite3.connect(live / "board.sqlite3")) as dest,
        ):
            source.backup(dest)
        worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]

        def history():
            raw = subprocess.check_output(
                [
                    Path(worker).with_name("hug" + SUFFIX),
                    "run",
                    "posts.py:recent_posts",
                    "--limit",
                    "50",
                ],
                cwd=live,
                env=environment(worker),
                timeout=10,
            )
            self.assertNotIn(b"@example.org", raw)
            rows = json.loads(raw)["items"]
            for row in rows:
                self.assertEqual(set(row), {"text", "created"})
            return [row["text"] for row in rows]

        prior = history()
        self.assertEqual(len(prior), count)
        repair = str(step).startswith("repair")
        number = int(str(step).removeprefix("repair"))
        driver = (HERE / "native_maintenance_window.py").read_bytes()
        (live / "expected.json").write_text(json.dumps(prior), encoding="utf-8")
        call = f"\n_app = _observe({number}, {repair})\n"
        (live / "instrumented.py").write_bytes(
            files["app.py"] + b"\n" + driver + call.encode()
        )
        subprocess.run(
            [HUG, "ui", "instrumented.py"],
            cwd=live,
            env=environment(sys.executable) | {"QT_QPA_PLATFORM": "offscreen"},
            timeout=30,
            check=True,
        )
        self.assertTrue((live / "finished").exists())
        self.assertEqual(history(), [f"Native at {number} <b>literal</b>", *prior])

    def test_ten_changes_and_renames(self):
        worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cli = Path(worker).with_name("hug" + SUFFIX)
        self.assertEqual(HUG.read_bytes(), cli.read_bytes())
        root = self.project({"posts.py": POSTS})
        self.compose(root)
        checkpoints = {}
        expected = START.copy()
        with self.open_page(root) as w:
            self.wait(lambda: w.draft and not w.pending and w.selection)
            for step, change in enumerate(STEPS, 1):
                visual = step in TABLE or step in LAYOUT
                path = "app.py" if visual else "posts.py"
                expected[path] = edit(expected[path], *change)
                if visual:
                    self.edit(w, step)
                else:
                    before = w.draft.opened["revision"]
                    (root / path).write_bytes(expected[path].encode())
                    self.wait(
                        lambda before=before: (
                            w.draft
                            and w.draft.opened["revision"] != before
                            and not w.pending
                        )
                    )
                files = {p.name: p.read_bytes() for p in root.iterdir()}
                self.assertEqual(
                    files,
                    {name: text.encode() for name, text in expected.items()},
                    step,
                )
                subprocess.run(
                    [cli, "check", "--strict", path],
                    cwd=root,
                    env=environment(worker),
                    check=True,
                    timeout=10,
                )
                if step in TABLE:
                    checkpoints[step] = files
        live = self.project({})
        for step in TABLE:
            self.checkpoint(live, checkpoints[step], step)
        for step in (2, 10):
            copy = self.project(checkpoints[step])
            with self.open_page(copy) as w:
                repaired = self.repair(w, copy, step)
            self.checkpoint(self.project({}), repaired, f"repair{step}")


if __name__ == "__main__":
    unittest.main()
