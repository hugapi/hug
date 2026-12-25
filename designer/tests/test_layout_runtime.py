"""Installed page editing and separate trusted board checks in disposable projects."""

import difflib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import EXAMPLES, HUG, RUNTIME, api, environment, request, server

BOARD = (EXAMPLES / "board/board.py").read_bytes()
EDITS = [
    {"op": "text", "path": [0], "value": "Dispatches"},
    {"op": "button", "path": [1], "value": "Share"},
    {
        "op": "insert",
        "path": [],
        "at": 1,
        "kind": "text",
        "value": "Use fictional posts.",
    },
]


def expected_board():
    """Independent expected bytes. Only these known fixtures may be launched."""
    newline = b"\r\n" if b"\r\n" in BOARD else b"\n"
    return (
        BOARD.replace(b'"Post board"', b'"Dispatches"')
        .replace(
            b'focus_on_success="text",',
            b'focus_on_success="text",' + newline + b'        button="Share",',
        )
        .replace(
            b"        composer,",
            b'        hug.text("Use fictional posts."),'
            + newline
            + b"        composer,",
        )
    )


def changed_lines(diff):
    return [
        line
        for line in diff.splitlines()
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]


def without_tokens(body):
    return re.sub(r'name="_hug_csrf" value="[^"]+"', "", body)


class LayoutRuntime(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="gui page ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "board.py"
        self.settings = self.root / "board.hug.toml"
        self.source.write_bytes(BOARD)

    def designer(self):
        return server(
            self.root,
            HUG,
            "design",
            "board.py:home",
            "--no-open",
            python=sys.executable,
        )

    def edit(self, before, expected, edits):
        with self.designer() as url:
            opened = api(url, "open", target=0)
            self.assertEqual(opened["page"]["name"], "home")
            self.assertNotIn("_email", json.dumps(opened))
            draft = {"target": 0, "revision": opened["revision"], "edits": edits}
            preview = api(url, "layout", mode="preview", **draft)
            self.assertNotIn("<form", preview["html"])
            self.assertNotIn("<script", preview["html"])
            self.assertIn("Dispatches", preview["html"])
            self.assertIn("Use fictional posts.", preview["html"])
            review = api(url, "layout", mode="review", **draft)
            self.assertEqual(review["html"], preview["html"])
            diff = "\n".join(
                difflib.unified_diff(
                    before.decode().splitlines(), expected.decode().splitlines(), n=0
                )
            )
            self.assertEqual(changed_lines(review["diff"]), changed_lines(diff))
            self.assertEqual(self.source.read_bytes(), before)
            self.assertEqual(list(self.root.iterdir()), [self.source])
            saved = api(url, "layout", mode="save", digest=review["digest"], **draft)
            self.assertNotEqual(saved["revision"], opened["revision"])
            self.assertEqual(saved["html"], preview["html"])
            self.assertEqual(self.source.read_bytes(), expected)
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )
        self.assertEqual(list(self.root.iterdir()), [self.source])
        return opened, saved

    def test_board_save_second_edit_and_runtime(self):
        expected = expected_board()
        _, saved = self.edit(BOARD, expected, EDITS)
        second = expected.replace(b'button="Share"', b'button="Send"')
        reopened, _ = self.edit(
            expected, second, [{"op": "button", "path": [2], "value": "Send"}]
        )
        self.assertEqual(reopened["page"], saved["page"])
        self.assertEqual(reopened["revision"], saved["revision"])
        self.assertEqual(self.source.read_bytes(), second)
        # Exercise known copies only after checking the complete saved source.
        self.live_board(BOARD, "Post board", "Create Post")
        self.live_board(second, "Dispatches", "Send")

    def live_board(self, source, heading, caption):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "board.py").write_bytes(source)
            with server(project, HUG, "dev", "board.py", python=RUNTIME) as url:
                first, cookie = request(url)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', first)[1]
                html = without_tokens(first)
                self.assertIn(f"<h1>{heading}</h1>", html)
                self.assertIn(f">{caption}</button>", html)
                if source != BOARD:
                    self.assertLess(
                        html.index("Use fictional posts."), html.index("<form")
                    )
                headers = {"Content-Type": "application/x-www-form-urlencoded"}
                values = {
                    "_hug_csrf": token,
                    "_hug_form": "create_post",
                    "email": "sender@example.org",
                    "text": "Fictional post",
                }
                request(url, "/", urlencode(values), headers, 403)
                headers["Cookie"] = cookie.split(";", 1)[0]
                invalid = urlencode(values | {"email": "bad", "text": " "})
                failure = without_tokens(request(url, "/", invalid, headers, 400)[0])
                self.assertIn("email address", failure)
                self.assertIn("whitespace", failure)
                self.assertFalse((project / "board.sqlite3").exists())
                for number in range(21):
                    body = urlencode(values | {"text": f"Note {number:02}"})
                    request(url, "/", body, headers, 303)
                saved = without_tokens(request(url, headers=headers)[0])
                self.assertIn('data-refresh-on="create_post"', saved)
                self.assertIn('value="sender@example.org"', saved)
                self.assertRegex(
                    saved, r'<input(?=[^>]*name="text" autofocus)(?=[^>]*value="")'
                )
                self.assertNotIn('aria-invalid="true"', saved)
                second = without_tokens(request(url)[0])
                self.assertNotIn("sender@example.org", second)
                self.assertIn("Note 20", second)
                self.assertNotIn("Note 00", second)
                href = re.search(r'data-page="older" href="([^"]+)"', second)[1]
                older = without_tokens(request(url, unescape(href))[0])
                self.assertIn("Note 00", older)
                self.assertNotIn("sender@example.org", older)
            # Read after stopping the app, through another process.
            result = subprocess.run(
                [HUG, "run", "recent_posts"],
                cwd=project,
                env=environment(RUNTIME),
                capture_output=True,
                check=True,
                timeout=10,
            )
            rows = json.loads(result.stdout)["items"]
            self.assertEqual(len(rows), 20)
            self.assertTrue(all(set(row) == {"created", "text"} for row in rows))

    def test_stale_or_different_edits_and_behavior_changes_never_write(self):
        with self.designer() as url:
            opened = api(url, "open", target=0)
            draft = {"target": 0, "revision": opened["revision"], "edits": EDITS}
            review = api(url, "layout", mode="review", **draft)
            for edit in [
                {"op": "remove", "path": [1]},
                {"op": "duplicate", "path": [2]},
                {"op": "text", "path": [2], "value": "canary"},
                {"op": "wrap", "path": [1], "kind": "row"},
            ]:
                message = api(
                    url,
                    "layout",
                    mode="review",
                    status=409,
                    **(draft | {"edits": [edit]}),
                )
                self.assertNotIn("canary", message)
            different = draft | {"edits": EDITS[:1]}
            for changed in [different, draft]:
                digest = review["digest"] if changed is different else "wrong"
                api(url, "layout", mode="save", digest=digest, status=409, **changed)
            self.assertEqual(self.source.read_bytes(), BOARD)
            self.assertFalse(self.settings.exists())
            manual = b'# From a text editor\n[create_post]\nbutton = "Post"\n'
            self.settings.write_bytes(manual)
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )
            self.assertEqual(self.source.read_bytes(), BOARD)
            draft["revision"] = api(url, "open", target=0)["revision"]
            review = api(url, "layout", mode="review", **draft)
            external = BOARD.replace(b"Post board", b"News board")
            self.source.write_bytes(external)
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )
        self.assertEqual(self.source.read_bytes(), external)
        self.assertEqual(self.settings.read_bytes(), manual)
        self.assertCountEqual(self.root.iterdir(), [self.source, self.settings])

    def test_bound_resources_stay_opaque_in_form_and_table(self):
        source = b"""from functools import partial
from pathlib import Path

import hug

Path("imported").touch()

def rename(title: str, *, _book_id):
    raise AssertionError("no writes")

def chapters(*, _book_id):
    raise AssertionError("no reads")

@hug.page("/desk")
def home():
    return hug.column(
        hug.heading("Desk"),
        hug.form(partial(rename, _book_id="resource-canary")),
        hug.table(partial(chapters, _book_id="resource-canary"), columns=["chapter"]),
    )
"""
        self.source.write_bytes(source)
        with self.designer() as url:
            opened = api(url, "open", target=0)
            self.assertTrue(opened["readonly"])
            self.assertNotIn("resource-canary", json.dumps(opened))
            self.assertNotIn("_book_id", json.dumps(opened))
            children = opened["page"]["root"]["children"]
            self.assertEqual(
                [c["kind"] for c in children], ["heading", "opaque", "opaque"]
            )
            for index in (1, 2):
                error = api(
                    url,
                    "layout",
                    mode="review",
                    status=409,
                    target=0,
                    revision=opened["revision"],
                    edits=[{"op": "button", "path": [index], "value": "Save"}],
                )
                self.assertNotIn("resource-canary", error)
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_conditional_page_is_opaque_and_cannot_use_form_save(self):
        guarded = b"""import hug

@hug.page("/")
def home():
    if authorized():
        return hug.text("private-canary")
    return hug.text("Sign in")
"""
        self.source.write_bytes(guarded)
        with self.designer() as url:
            opened = api(url, "open", target=0)
            self.assertEqual(opened["page"]["root"]["kind"], "opaque")
            self.assertTrue(opened["readonly"])
            self.assertNotIn("private-canary", json.dumps(opened))
            draft = {"target": 0, "revision": opened["revision"]}
            edit = {"op": "text", "path": [], "value": "Changed"}
            for edits, status in [([edit], 409), ([edit | {"start": 0}], 400)]:
                result = api(
                    url, "layout", mode="review", edits=edits, status=status, **draft
                )
                self.assertNotIn("private-canary", result)
            api(url, "review", overrides={"button": "Send"}, status=409, **draft)
            api(
                url,
                "save",
                overrides={"button": "Send"},
                digest="wrong",
                status=409,
                **draft,
            )
        self.assertEqual(self.source.read_bytes(), guarded)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_static_preview_review_and_save_do_not_import(self):
        marker = b'from pathlib import Path\nPath("imported").touch()\n'
        guarded = marker + BOARD
        self.source.write_bytes(guarded)
        self.edit(guarded, marker + expected_board(), EDITS)
        self.assertEqual(list(self.root.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()
