"""Compose a board, review changes via the web API and use both live apps."""

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import qt_roundtrip as qt
from test_runtime import HUG, api, environment, server, source_argument

SUCCESS = qt.CREATED.replace(
    b"hug.form(create_post)",
    b'hug.form(create_post, clear_on_success=["text"], focus_on_success="text")',
)
FINAL = SUCCESS.replace(b"page_size=20", b"page_size=1")


class Board(unittest.TestCase):
    native = qt.Board.native
    linked = qt.Board.linked
    create = qt.Board.create
    wait = qt.Board.wait
    setUpClass = classmethod(qt.Board.setUpClass.__func__)

    def change(self, url, operation, expected):
        doc = api(url, "open", target=0)
        self.linked(doc["page"])
        draft = {"target": 0, "revision": doc["revision"], "operation": operation}
        review = api(url, "manage", mode="review", **draft)
        self.assertNotIn("_email", str(review))
        before = self.source.read_bytes()
        commit = dict(draft, digest=review["digest"], mode="save")
        api(url, "manage", status=409, acknowledged=False, **commit)
        self.assertEqual(self.source.read_bytes(), before)
        api(url, "manage", acknowledged=True, **commit)
        self.assertEqual(self.source.read_bytes(), expected)

    def test_interleaved(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = root / "app.py"
        posts = root / "posts.py"
        posts.write_bytes(qt.POSTS)
        self.create(root)
        self.assertEqual(self.source.read_bytes(), qt.CREATED)
        with server(
            root,
            HUG,
            "design",
            "--web",
            "--no-open",
            "app.py:home",
            python=sys.executable,
        ) as url:
            self.change(
                url,
                {
                    "kind": "set_form_success",
                    "path": [2],
                    "clear_on_success": ["text"],
                    "focus_on_success": "text",
                },
                SUCCESS,
            )
            self.change(
                url,
                {
                    "kind": "set_table_options",
                    "path": [3],
                    "columns": ["created", "text"],
                    "page_size": 1,
                    "refresh_every": None,
                },
                FINAL,
            )
        with self.native(
            "--source", source_argument(self.source), "--function", "home"
        ) as w:
            self.wait(lambda: w.draft and w.selection)
            self.linked(w.draft.opened["page"])
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["app.py", "posts.py"])
        self.assertEqual(posts.read_bytes(), qt.POSTS)

        # Run only an isolated copy. Reuse the framework's offscreen desktop
        # driver, which expects two seeds, one-row pages and success refresh.
        live = root / "live"
        live.mkdir()
        (live / "posts.py").write_bytes(qt.POSTS.removeprefix(qt.qt.MARKER))
        script = (HERE.parents[2] / "tests/test_desktop_coexistence.py").read_text()
        (driver,) = (
            node
            for node in ast.parse(script).body
            if isinstance(node, ast.FunctionDef) and node.name == "_drive"
        )
        (live / "app.py").write_bytes(FINAL)
        for seed in ("First seed", "Second seed"):
            subprocess.run(
                [HUG, "run", "posts.py:create_post", "seed@example.org", seed],
                cwd=live,
                env=environment(sys.executable),
                check=True,
                timeout=10,
            )
        with server(
            live, HUG, "ui", "--web", "--no-open", "app.py", python=sys.executable
        ) as url:
            # The native process alone uses a test entry point with the observer.
            (live / "instrumented.py").write_text(
                FINAL.decode()
                + "\n"
                + ast.get_source_segment(script, driver)
                + '\n_app = _drive(".")\n'
            )
            subprocess.run(
                [
                    os.environ["HUG_STUDIO_BROWSER_PYTHON"],
                    "-IB",
                    str(HERE / "native_board_web.py"),
                    url.geturl(),
                    str(HUG),
                    sys.executable,
                ],
                cwd=live,
                check=True,
                timeout=55,
            )
        self.assertEqual(self.source.read_bytes(), FINAL)
        self.assertEqual(posts.read_bytes(), qt.POSTS)


if __name__ == "__main__":
    unittest.main()
