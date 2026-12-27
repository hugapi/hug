"""Replay the offline owner's worked board in a blank project, using a trusted wheel."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

from test_runtime import HUG, request, server


class BoardWalkthrough(unittest.TestCase):
    def cli(self, *args):
        python = sys.executable if args[0] == "run" else "missing-interpreter"
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=python),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result)
        return result.stdout

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = folder / "blank project"
        self.root.mkdir()
        self.script = self.root / "board.py"
        self.assertIn("docs", self.cli("--help"))
        self.assertIn("--manual", self.cli("docs", "--help"))
        guide = folder / "guide"
        self.cli("docs", "--manual", "--build", guide)
        manual = (guide / "docs/2.-message-board/index.html").read_text(
            encoding="utf-8"
        )
        for instruction in (
            "hug check --strict board.py",
            "hug ui board.py",
            "hug web board.py",
            "hug dev board.py",
            "page_size=1",
            "hug run recent_posts --limit 1",
            "hug inspect recent_posts --json",
        ):
            self.assertIn(instruction, manual)
        snippets = re.findall(
            r'<code class="language-python">(.*?)</code>', manual, re.DOTALL
        )
        self.multiline, self.relationship, self.source = map(unescape, snippets)
        self.assertIn("hug.Reference(", self.relationship)
        self.assertEqual(list(self.root.iterdir()), [])
        self.save()

    def save(self):
        self.script.write_text(self.source, encoding="utf-8")
        self.cli("check", "--strict", "board.py")

    def edit(self, before, after):
        self.assertEqual(self.source.count(before), 1, before)
        self.source = self.source.replace(before, after)
        self.save()

    def reader(self, *args):
        output = self.cli("run", "recent_posts", *args)
        self.assertNotIn("ada@example.org", output)
        rows = json.loads(output)["items"]
        for row in rows:
            self.assertEqual(set(row), {"created", "text"})
        return [row["text"] for row in rows]

    def session(self, host):
        status, cookie, page = request(host)
        self.assertEqual(status, 200)
        self.assertNotIn("ada@example.org", page)
        fields = {
            "_hug_form": "create_post",
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "email": "ada@example.org",
        }
        return page, {"Cookie": cookie.split(";")[0]}, fields

    def test_worked_tutorial_uses_one_row_for_the_second_edit(self):
        with server(self.root, "board.py", dev=True) as host:
            _, headers, form = self.session(host)
            invalid = dict(form, email="bad", text="")
            self.assertEqual(request(host, invalid, **headers)[0], 400)
            self.assertFalse((self.root / "board.sqlite3").exists())
            self.assertEqual(request(host, dict(form, text="Hello"), **headers)[0], 303)
        self.edit("    text: Annotated[str, hug.NonEmpty()],\n", self.multiline)
        self.edit("page_size=20", "page_size=1")
        with server(self.root, "board.py", dev=True) as host:
            page, headers, form = self.session(host)
            self.assertIn("<td>Hello</td>", page)
            self.assertIn('<textarea rows="5"', page)
            self.assertEqual(request(host, dict(form, text="  "), **headers)[0], 400)
            message = "Two\nlines"
            self.assertEqual(request(host, dict(form, text=message), **headers)[0], 303)
            page = request(host, **headers)[2]
            self.assertIn('name="text" autofocus', page)
            self.assertIn('value="ada@example.org"', page)
            self.assertNotIn("<td>Hello</td>", page)
            older = unescape(re.search(r'data-page="older" href="([^"]+)"', page)[1])
            self.assertIn("<td>Hello</td>", request(host, path=older, **headers)[2])
            self.assertEqual(self.reader("--limit", "1"), [message])
            self.assertEqual(self.reader(), [message, "Hello"])
        info = json.loads(self.cli("inspect", "recent_posts", "--json"))
        self.assertEqual(
            {f["name"] for f in info["output_fields"]}, {"created", "text"}
        )

    def test_owner_card_changes_keep_reader_defaults_separate(self):
        messages = [f"Post {i:02}" for i in range(21)]
        with server(self.root, "board.py", dev=True) as host:
            _, headers, form = self.session(host)
            for text in messages:
                self.assertEqual(
                    request(host, dict(form, text=text), **headers)[0], 303
                )
        newest = messages[::-1]
        edits = [
            ("    text: Annotated[str, hug.NonEmpty()],\n", self.multiline),
            ("page_size=20", "page_size=10"),
            ('"Post board"', '"Dispatches"'),
            ("        create_post,", '        create_post, button="Share",'),
            ('columns=["created", "text"]', 'columns=["text", "created"]'),
            ("refresh_every=30", "refresh_every=15"),
            (
                "        composer,",
                '        hug.text("Use fictional data."),\n        composer,',
            ),
            ("rows=5", "rows=7"),
            ("limit: int = 20", "limit: int = 5"),
            ("            refresh_every=15,\n", ""),
        ]
        for step, edit in enumerate(edits, 1):
            self.edit(*edit)
            with (
                self.subTest(step=step),
                server(self.root, "board.py", dev=True) as host,
            ):
                page, headers, form = self.session(host)
                self.assertIn(f'<textarea rows="{5 if step < 8 else 7}"', page)
                title = "Dispatches" if step >= 3 else "Post board"
                self.assertIn(f"<title>{title}</title>", page)
                if step >= 4:
                    self.assertIn(">Share</button>", page)
                if step >= 7:
                    self.assertLess(
                        page.index("Use fictional data."), page.index("<form")
                    )
                table = request(host, **{"X-Hug-Table": "recent_posts"})[2]
                self.assertNotIn("ada@example.org", table)
                size = 20 if step == 1 else 10
                self.assertEqual(
                    re.findall(r"<td>(Post \d+)</td>", table), newest[:size]
                )
                self.assertEqual(
                    re.findall(r'<th scope="col">([^<]+)</th>', table),
                    ["Created", "Text"] if step < 5 else ["Text", "Created"],
                )
                self.assertIn('data-refresh-on="create_post"', table)
                limit = 20 if step < 9 else 5
                help_text = self.cli("run", "recent_posts", "--help")
                self.assertRegex(help_text, rf"--limit [^\n]+\(default {limit}\)")
                self.assertEqual(self.reader(), newest[:limit])
                self.assertEqual(self.reader("--limit", "12"), newest[:12])
                if step < 10:
                    self.assertIn(f'data-seconds="{30 if step < 6 else 15}"', table)
                    continue
                self.assertNotIn("data-seconds=", table)
                enhanced = headers | {"X-Hug-Form": "create_post"}
                self.assertEqual(
                    request(host, dict(form, text="New"), **enhanced)[0], 303
                )
                feedback = request(host, **enhanced)[2]
                self.assertIn("<tbody><tr><td>New</td>", feedback)
                self.assertEqual(self.reader(), ["New", *newest[:4]])
