"""A single reviewed board example on an installed native and web renderer."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._browser_fixture import launch_browser

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
with patch.object(sys, "path", [str(PROJECT / "tests"), *sys.path]):
    import test_web_command
    from test_runtime import HUG

CASE = json.loads((HERE / "post.json").read_text(encoding="utf-8"))


class BoardExample(unittest.TestCase):
    launch = test_web_command.WebCommand.launch

    def setUp(self):
        test_web_command.WebCommand.setUp(self)
        shutil.copyfile(PROJECT / "examples/board/board.py", self.root / "board.py")
        self.assertFalse((self.root / "board.sqlite3").exists())

    def check_store(self, expected):
        # A separate, read-only function invocation checks the committed state.
        data = subprocess.check_output(
            [HUG, "run", "board.py:recent_posts", "--limit", "2"],
            cwd=self.root,
            env=self.env,
            timeout=5,
            stderr=subprocess.PIPE,
        )
        rows = json.loads(data)["items"]
        for row in rows:
            self.assertEqual(set(row), {"created", "text"})
        self.assertEqual([row["text"] for row in rows], expected)

    def check_success(self, **observed):
        self.assertEqual(observed, CASE["after_submit"])
        self.check_store(CASE["after_submit"]["messages"])

    def test_web(self):
        self.web(scripts=True)

    def test_web_without_scripts(self):
        self.web(scripts=False)

    def web(self, scripts):
        from playwright.sync_api import expect, sync_playwright

        with (
            self.launch("web", "--no-open", "board.py") as host,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context(java_script_enabled=scripts) as context,
        ):
            page = context.new_page()
            posts = []
            page.on(
                "request", lambda r: posts.append(r.url) if r.method == "POST" else None
            )
            page.goto(f"http://{host}/")
            expect(page.get_by_role("heading", name="Post board")).to_be_visible()
            fields = {name: page.get_by_label(name.title()) for name in CASE["draft"]}
            for name, field in fields.items():
                field.fill(CASE["draft"][name])
            self.assertEqual(posts, [])
            self.check_store([])
            with page.expect_response(lambda r: r.request.method == "POST") as saved:
                page.get_by_role("button", name="Create Post").press("Enter")
            self.assertEqual(saved.value.status, 303)
            table = page.get_by_role("table")
            expect(table).to_be_visible()
            expect(fields["text"]).to_be_focused()
            expect(fields["text"]).not_to_have_attribute("aria-invalid", "true")
            self.assertNotIn(CASE["draft"]["email"], table.inner_text())
            self.assertEqual(len(posts), 1)
            self.check_success(
                email=fields["email"].input_value(),
                text=fields["text"].input_value(),
                focus=page.locator(":focus").get_attribute("name"),
                columns=table.get_by_role("columnheader").all_inner_texts(),
                messages=table.locator("tbody tr td:nth-child(2)").all_inner_texts(),
            )
