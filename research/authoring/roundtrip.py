"""Trusted, disposable Studio board exercise. See roundtrip.md before running."""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlencode

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive", type=Path, help="Trusted full Studio source export")
parser.add_argument("runtime", type=Path, help="Absolute path to Hug-only Python")
args = parser.parse_args()
if not args.runtime.is_absolute() or os.environ.get("QT_QPA_PLATFORM") != "offscreen":
    parser.error("Use QT_QPA_PLATFORM=offscreen and an absolute interpreter path")
sys.path.insert(0, str(args.archive.resolve() / "designer/tests"))

import qt_roundtrip as qt
import test_editor as web
from playwright.sync_api import expect

from test_runtime import request, server, source_argument

EDGE = "refresh_on=create_post_form.success"
EXTERNAL = qt.CREATED.replace(b"Community board", b"Saturday news")


class RoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(
            [
                args.runtime,
                "-I",
                "-c",
                "import hug, importlib.util, sys; sys.exit(importlib.util.find_spec('hug_studio') is not None)",
            ],
            check=True,
            timeout=10,
        )
        qt.Board.setUpClass()
        cls.addClassCleanup(web.Editor.doClassCleanups)
        web.Editor.setUpClass()

    def start_browser(self, target):
        editor = web.Editor()
        # Close the editor before reopening this project.
        editor.addCleanup = self.cleanup.callback
        editor.project = self.project
        editor.start(target)
        return editor

    def create_web(self):
        editor = self.start_browser(".")
        p = editor.page
        p.get_by_role("dialog").get_by_role("button", name="New page").click()
        p.locator("#new-heading").fill("Community board")
        p.get_by_role("button", name="Create draft").click()
        p.get_by_role("button", name="Add text", exact=True).click()
        p.locator("#prop-text").fill("Share neighborhood news.")
        p.get_by_role("button", name="Add form · create_post in posts.py").click()
        p.get_by_role("button", name="Add table · recent_posts in posts.py").click()
        p.get_by_label("Public columns").fill("created, text")
        p.get_by_role("button", name="Add table", exact=True).click()
        p.locator("#prop-refresh_on").select_option("create_post_form")
        editor.review()
        expect(p.locator("#body pre")).to_contain_text(EDGE)
        expect(p.locator("#body pre")).not_to_contain_text("_email")
        self.assertFalse(self.app.exists())
        p.locator(".ack input").check()
        editor.save()

    def edit_web(self, stale):
        editor = self.start_browser("app.py:home")
        p = editor.page
        expect(p.locator("#function")).to_have_text("home")
        if not stale:
            expect(editor.preview.locator("h1")).to_have_text("Saturday news")
        editor.manage("Change table refresh")
        binding = p.get_by_label("Refresh after")
        expect(binding).to_have_value("create_post_form")
        binding.select_option("")
        p.get_by_role("button", name="Review change", exact=True).click()

        def approve(label, conflict=False):
            panel = p.get_by_role("dialog")
            expect(panel.locator(".proposed-file h3")).to_have_text("app.py")
            expect(panel.locator("pre")).to_contain_text(EDGE)
            save = panel.get_by_role("button", name=label, exact=True)
            expect(save).to_be_disabled()
            panel.get_by_role("checkbox").check()
            if conflict:
                self.app.write_bytes(EXTERNAL)
            save.click()
            if conflict:
                expect(panel.get_by_role("alert")).to_contain_text("changed")
            else:
                expect(panel).to_be_hidden()

        approve("Save page change", stale)
        if not stale:
            self.disconnected()
            p.locator("#reverse").click()
            approve("Undo page change")

    def edit_native(self, stale):
        board = qt.Board()
        with board.native(
            "--source", source_argument(self.app), "--function", "home"
        ) as w:
            board.wait(lambda: w.draft and w.selection)
            board.linked(w.draft.opened["page"])
            if not stale:
                heading = w.draft.opened["page"]["root"]["children"][0]
                self.assertEqual(
                    heading["properties"]["text"]["value"], "Saturday news"
                )
            w.select("0.3")
            w.commands["options"].trigger()
            options = board.app.activeModalWidget()
            options.connection.setCurrentIndex(0)
            self.assertEqual(
                options.operation(), {"kind": "connect", "path": [3], "binding": None}
            )
            options.review.click()

            def approve(conflict=False):
                board.wait(
                    lambda: board.app.activeModalWidget() and not w.pending and w.saving
                )
                dialog = board.app.activeModalWidget()
                fields = {
                    c.accessibleName(): c.toPlainText()
                    for c in dialog.findChildren(qt.QPlainTextEdit)
                }
                self.assertIn(EDGE, fields["Python changes"])
                save = dialog.findChild(qt.QDialogButtonBox).button(
                    qt.QDialogButtonBox.StandardButton.Save
                )
                self.assertFalse(save.isEnabled())
                dialog.findChild(qt.QCheckBox).click()
                if conflict:
                    self.app.write_bytes(EXTERNAL)
                save.click()
                board.wait(lambda: not w.pending and not w.saving)

            approve(stale)
            if stale:
                self.assertIn("changed", options.review_error.text())
                options.reject()
            else:
                self.disconnected()
                w.reverse_page.trigger()
                approve()

    def disconnected(self):
        self.assertEqual(
            self.app.read_bytes(),
            EXTERNAL.replace(
                b"            refresh_on=create_post_form.success,\n", b""
            ),
        )

    def run_board(self):
        cli = args.runtime.with_name("hug" + args.runtime.suffix)

        def launch():
            return server(
                self.project,
                cli,
                "ui",
                "--web",
                "--no-open",
                "app.py",
                python=args.runtime,
            )

        with launch() as url:
            first, cookie = request(url)
            self.assertTrue((self.project / "imported").exists())
            self.assertIn("Saturday news", first)
            self.assertIn('data-refresh-on="create_post"', first)
            values = {
                "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', first)[1],
                "_hug_form": "create_post",
                "email": "owner@example.org",
                "text": "Welcome everyone",
            }
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": cookie.split(";", 1)[0],
            }
            request(url, "/", urlencode(values), headers, 303)
        self.assertTrue((self.project / "board.sqlite3").is_file())
        with launch() as url:
            public, _ = request(url)
            self.assertEqual(public.count(values["text"]), 1)
            self.assertNotIn(values["email"], public)
            self.assertNotIn("_email", public)

    def exercise(self, create, edit):
        self.project = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.app = self.project / "app.py"
        (self.project / "posts.py").write_bytes(qt.POSTS)
        with ExitStack() as self.cleanup:
            create()
        self.assertEqual(self.app.read_bytes(), qt.CREATED)
        with ExitStack() as self.cleanup:
            edit(True)
        self.assertEqual(self.app.read_bytes(), EXTERNAL)
        with ExitStack() as self.cleanup:
            edit(False)
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.project.iterdir()},
            {"app.py": EXTERNAL, "posts.py": qt.POSTS},
        )
        self.run_board()

    def test_web_to_native(self):
        self.exercise(self.create_web, self.edit_native)

    def test_native_to_web(self):
        self.exercise(lambda: qt.Board().create(self.project), self.edit_web)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
