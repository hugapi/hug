"""Compose a board, review changes via the web API and use both live apps."""

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import qt_board_creation
import qt_roundtrip as qt
from board_fixture import ENTRY, POSTS
from test_layout_runtime import changed_lines
from test_runtime import HUG, api, environment, server, source_argument

SUCCESS = qt.CREATED.replace(
    b"hug.form(create_post)",
    b'hug.form(create_post, clear_on_success=["text"], focus_on_success="text")',
)
FINAL = SUCCESS.replace(b"page_size=20", b"page_size=1")


FIRST_SAVE = qt.CREATED.replace(
    b"hug.form(create_post)",
    b"""hug.form(
        create_post,
        clear_on_success=["text"],
        focus_on_success="text",
    )""",
).replace(b"page_size=20", b"page_size=1")


class Board(unittest.TestCase):
    native = qt.Board.native
    linked = qt.Board.linked
    create = qt.Board.create
    new_page = qt.Board.new_page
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

    def compose(self, root):
        """Drive the same public tutorial through the installed native widgets."""
        key = qt.Qt.Key
        press = qt.QTest.keyClick
        type_text = qt.QTest.keyClicks
        with self.native("--project", str(root)) as w:
            form = self.new_page(w)

            def advance(target):
                self.wait(
                    lambda: (
                        form.isActiveWindow()
                        and self.app.focusWidget() is not None
                        and form.isAncestorOf(self.app.focusWidget())
                    )
                )
                for _ in range(8):
                    if target.hasFocus():
                        return
                    self.assertIsNotNone(self.app.focusWidget())
                    press(self.app.focusWidget(), key.Key_Tab)
                self.fail(f"Could not reach {target.accessibleName()} by keyboard")

            advance(form.heading)
            type_text(form.heading, "Neighborhood board")
            advance(form.writer)
            press(form.writer, key.Key_Down)
            advance(form.caption)
            type_text(form.caption, "Share a post")
            advance(form.success.clear)
            press(form.success.clear, key.Key_End)
            self.assertEqual(form.success.clear.currentItem().text(), "text")
            press(form.success.clear, key.Key_Space)
            advance(form.success.focus)
            press(form.success.focus, key.Key_End)
            advance(form.reader)
            press(form.reader, key.Key_Down)
            advance(form.columns)
            type_text(form.columns, "created, text")
            advance(form.page_size)
            self.assertEqual(form.page_size.value(), 20)
            advance(form.poll)
            type_text(form.poll, "30")
            advance(form.link)
            press(form.link, key.Key_Space)
            advance(form.summary)
            self.assertIn("30 seconds", form.summary.toPlainText())

            for cancel in (True, False):
                advance(form.preview)
                press(form.preview, key.Key_Return)
                self.wait(
                    lambda: (
                        not w.pending
                        and self.app.activeModalWidget() not in (None, form)
                    )
                )
                dialog = self.app.activeModalWidget()
                details = {
                    item.accessibleName(): item.toPlainText()
                    for item in dialog.findChildren(qt.QPlainTextEdit)
                }
                self.assertIn("No access provider", details["Access and effects"])
                self.assertEqual(
                    changed_lines(details["Python changes"]),
                    ["+" + line for line in ENTRY.decode().splitlines()],
                )
                self.assertEqual(list(root.iterdir()), [root / "posts.py"])
                if cancel:
                    press(dialog, key.Key_Escape)
                    self.wait(lambda: self.app.activeModalWidget() is form)
                    self.assertEqual(form.caption.text(), "Share a post")
                else:
                    save = dialog.findChild(qt.QDialogButtonBox).button(
                        qt.QDialogButtonBox.StandardButton.Save
                    )
                    self.assertFalse(save.isEnabled())
                    qt_board_creation.BoardCreation.confirm(self, dialog, save)
            self.assertEqual((root / "posts.py").read_bytes(), POSTS)
            self.assertEqual((root / "app.py").read_bytes(), ENTRY)
            self.assertEqual(
                sorted(p.name for p in root.iterdir()), ["app.py", "posts.py"]
            )

    def tutorial(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "posts.py").write_bytes(POSTS)
            self.compose(root)
            return (root / "app.py").read_bytes()

    def test_first_save(self):
        def configure(form):
            form.success.clear.setCurrentRow(1)
            self.assertEqual(form.success.clear.currentItem().text(), "text")
            qt.QTest.keyClick(form.success.clear, qt.Qt.Key.Key_Space)
            form.success.focus.setCurrentText("text")
            form.page_size.setValue(1)
            self.assertFalse(form.poll.text())

        root = self.prepare()
        self.create(root, configure=configure)
        self.assertEqual(ast.dump(ast.parse(FIRST_SAVE)), ast.dump(ast.parse(FINAL)))
        self.exercise(root, FIRST_SAVE)

    def prepare(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = root / "app.py"
        (root / "posts.py").write_bytes(qt.POSTS)
        return root

    def test_interleaved(self):
        root = self.prepare()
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
        self.exercise(root, FINAL)

    def exercise(self, root, expected):
        posts = root / "posts.py"
        self.assertEqual(self.source.read_bytes(), expected)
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
        (live / "app.py").write_bytes(self.source.read_bytes())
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
                self.source.read_text()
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
        self.assertEqual(self.source.read_bytes(), expected)
        self.assertEqual(posts.read_bytes(), qt.POSTS)


if __name__ == "__main__":
    if sys.argv[1:] == ["--compose-tutorial"]:
        Board.setUpClass()
        sys.stdout.buffer.write(Board().tutorial())
    else:
        unittest.main()
