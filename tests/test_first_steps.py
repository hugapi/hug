"""Follow the exported manual with only the wheel and copied code listings."""

import html
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_preview import offline, preview
from test_runtime import HUG, api_request, request, server

ROOT = Path(__file__).resolve().parents[1]


class FirstSteps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manual = tempfile.TemporaryDirectory()
        cls.addClassCleanup(manual.cleanup)
        cls.site = Path(manual.name) / "manual"
        subprocess.run(
            [HUG, "docs", ".", "--build", cls.site],
            cwd=ROOT,
            env=offline(),
            check=True,
            timeout=30,
        )

    def setUp(self):
        self.project = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def listing(self, guide, contains):
        page = (self.site / "docs" / guide / "index.html").read_text(encoding="utf-8")
        blocks = re.findall(
            r'<code class="language-python">(.*?)</code>', page, re.DOTALL
        )
        (example,) = [html.unescape(block) for block in blocks if contains in block]
        return example

    def test_post_a_shipping_quote_with_only_python(self):
        shipping = self.listing("1.-first-steps", "def calculate_shipping(weight:")
        (self.project / "file.py").write_text(shipping, encoding="utf-8")
        client = self.listing("troubleshooting", "from urllib.request")
        with server(self.project, "calculate_shipping", api=True) as host:
            status, schema = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            self.assertIn("/calculate-shipping", json.loads(schema)["paths"])
            output = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    client.replace("PORT", host.rsplit(":", 1)[1]),
                ],
                cwd=self.project,
                env=dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"),
                timeout=10,
                text=True,
            )
            self.assertEqual(output.strip(), "12.5")

    def test_file_selection_requires_the_live_form(self):
        counter = self.listing("file-input", "def count_lines")
        (self.project / "file.py").write_text(counter, encoding="utf-8")
        with preview(
            self.project, "ui", "--preview", "--no-open", "count_lines"
        ) as get:
            status, page = get()
            self.assertEqual(status, 200)
            self.assertRegex(page, r'<input type="file"[^>]+disabled')
            self.assertNotIn("<form", page)
        with server(self.project, "count_lines") as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn('enctype="multipart/form-data"', page)
            self.assertRegex(page, r'<input type="file"[^>]+name="document"')
            self.assertNotRegex(page, r'<input type="file"[^>]+disabled')

    def test_offline_board_is_the_tested_example(self):
        board = self.listing("2.-message-board", "class Post:")
        self.assertEqual(
            board, (ROOT / "examples/board/board.py").read_text(encoding="utf-8")
        )
        (self.project / "board.py").write_text(board, encoding="utf-8")
        subprocess.run(
            [HUG, "check", "--strict", "board.py"],
            cwd=self.project,
            env=offline(),
            check=True,
            timeout=10,
        )
        with server(self.project, "board.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("Post board", page)
            self.assertFalse((self.project / "board.sqlite3").exists())

    def test_explicit_shipping_target_picks_the_new_form(self):
        for name, marker in (
            ("file", "def calculate_shipping(weight:"),
            ("express", "from typing import Literal"),
        ):
            (self.project / f"{name}.py").write_text(
                self.listing("1.-first-steps", marker), encoding="utf-8"
            )
        target = "express.py:calculate_shipping"
        listing = subprocess.check_output(
            [HUG, "list"], cwd=self.project, env=offline(), text=True, timeout=10
        )
        self.assertIn(target, listing)
        with server(self.project, target) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn('name="speed"', page)
            self.assertIn('value="express"', page)

    def test_edited_board_pages_and_cli_share_public_history(self):
        board = self.listing("2.-message-board", "class Post:")
        field = self.listing("2.-message-board", "hug.TextArea").strip()
        edited = board.replace("text: Annotated[str, hug.NonEmpty()],", field).replace(
            "page_size=20", "page_size=1"
        )
        (self.project / "board.py").write_text(edited, encoding="utf-8")
        with server(self.project, "board.py", dev=True) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn('<textarea rows="5"', page)
            fields = dict(
                re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
            )
            email = "ada@example.org"
            for text, expected in [("Hello", 303), ("   ", 400), ("Two\nlines", 303)]:
                status, _, _ = request(
                    host,
                    fields | {"email": email, "text": text},
                    Cookie=cookie.split(";")[0],
                )
                self.assertEqual(status, expected)
            _, _, newest = request(host)
            self.assertNotIn("Hello", newest)
            older = re.search(r'data-page="older" href="([^"]+)"', newest)[1]
            status, _, previous = request(host, path=html.unescape(older))
            self.assertEqual(status, 200)
            self.assertIn("Hello", previous)
            self.assertIn('data-page="newest"', previous)
            output = subprocess.check_output(
                [HUG, "run", "recent_posts", "--limit", "1"],
                cwd=self.project,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                timeout=10,
            )
            (entry,) = json.loads(output)["items"]
            self.assertEqual(set(entry), {"text", "created"})
            self.assertEqual(entry["text"], "Two\nlines")
            self.assertNotIn(email, output)
