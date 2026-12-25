"""Distinguish static site previews from trusted loopback applications."""

import json
import os
import runpy
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

DESIGNER = Path(__file__).resolve().parents[2]
runtime = runpy.run_path(str(DESIGNER.parent / "tests/test_runtime.py"))
sys.path.insert(0, str(DESIGNER / "tests"))
from test_runtime import EXAMPLES, HUG, RUNTIME, api, environment, request, server

NOTE = "unpublished-editor-note"


class Sites(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def copy(self, example):
        directory = self.enterContext(
            tempfile.TemporaryDirectory(prefix="hug designer sites ")
        )
        self.root = Path(directory) / example
        shutil.copytree(EXAMPLES / example, self.root)
        self.script = self.root / f"{example}.py"

    def static(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            check=False,
            timeout=10,
            capture_output=True,
            text=True,
            env=environment(None),
        )
        self.assertEqual(result.returncode, status)
        return result.stdout + result.stderr

    def guard(self):
        # Even the preview of the project containing the guarded module must stay inert.
        with self.script.open("a", encoding="utf-8") as f:
            f.write(f'\n_private = "{NOTE}"\nopen("imported", "w").close()\n')

        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        self.addCleanup(
            lambda: self.assertTrue(snapshot() == before, "Preview changed the app.")
        )

    def design(self, target):
        return server(
            self.root, HUG, "design", target, "--no-open", python=sys.executable
        )

    def dev(self):
        return server(self.root, HUG, "dev", self.script.name, python=RUNTIME)

    def test_template_sketch_never_runs_the_journal(self):
        self.copy("blog")
        self.guard()
        with self.design("blog.py") as url, self.browser.new_page() as page:
            targets = api(url, "project")["targets"]
            self.assertEqual({item["name"] for item in targets}, {"home", "about"})
            for i, item in enumerate(targets):
                self.assertIn("page", item["surfaces"])
                opened = api(url, "open", target=i)
                route = "/" if item["name"] == "home" else "/about"
                self.assertEqual(opened["page"]["route"], route)
                self.assertTrue(opened["readonly"])
                self.assertEqual(opened["page"]["root"]["kind"], "opaque")
                for hidden in (NOTE, "The sound under the pier", "/assets/site.css"):
                    self.assertNotIn(hidden, json.dumps(opened))
                base = {"target": i, "revision": opened["revision"], "status": 409}
                api(url, "review", overrides={"button": "Edit"}, **base)
                api(
                    url,
                    "layout",
                    mode="review",
                    edits=[{"op": "text", "path": [], "value": "New title"}],
                    **base,
                )
            page.goto(url.geturl())
            page.locator(".target").filter(has_text="home").click()
            frame = page.frame_locator("#preview")
            expect(frame.get_by_text("Read-only section")).to_be_visible()
            expect(frame.locator("form, script, [href]")).to_have_count(0)
            expect(page.get_by_role("button", name="Edit layout")).to_have_count(0)
        with server(self.root, HUG, "ui", "--preview", "home", "--no-open") as url:
            html = request(url)[0]
            self.assertNotIn("<form", html)
            self.assertNotIn(NOTE, html)
            request(url, body=b"", status=405)

    def test_shared_navigation_theme_projection_and_failed_edit(self):
        self.copy("blog")
        base = self.root / "templates/base.html"
        home = self.root / "templates/home.html"
        theme = self.root / "assets/site.css"
        source = self.script.read_text(encoding="utf-8")
        source = source.replace(
            "    text: str", f'    text: str\n    _draft: str = "{NOTE}"'
        )
        source = source.replace("The sound under the pier", "Salt & <sea glass>")
        self.script.write_text(source, encoding="utf-8")
        home.write_text(
            home.read_text(encoding="utf-8").replace(
                "{{ entry.text }}",
                '{{ entry.text }} {{ entry._draft | default("Withheld") }}',
            ),
            encoding="utf-8",
        )
        shared = base.read_text(encoding="utf-8").replace("Low Tide", "Harbour log")
        base.write_text(
            shared.replace("{{ title }}", "{{ missing_title }}"), encoding="utf-8"
        )
        theme.write_text(
            theme.read_text(encoding="utf-8").replace("#fcfaf3", "#f1f7fa"),
            encoding="utf-8",
        )

        with (
            self.dev() as url,
            self.browser.new_page(
                java_script_enabled=False, viewport={"width": 320, "height": 780}
            ) as page,
        ):
            code, _, body = runtime["request"](url.netloc)
            self.assertEqual(code, 500)
            for value in (NOTE, "missing_title", str(self.root)):
                self.assertNotIn(value, body)
            base.write_text(shared, encoding="utf-8")
            page.goto(url.geturl())
            expect(page.locator("article")).to_have_count(3)
            expect(page.locator("article h2").first).to_have_text("Salt & <sea glass>")
            expect(page.locator("article p").first).to_contain_text("Withheld")
            expect(page.locator("article p")).to_have_count(3)
            self.assertNotIn(NOTE, page.content())
            for current in ("Journal", "About"):
                expect(page.locator("nav [aria-current=page]")).to_have_text(current)
                expect(page.locator(".brand")).to_have_text("Harbour log")
                expect(page.locator("html")).to_have_css(
                    "background-color", "rgb(241, 247, 250)"
                )
                self.assertTrue(
                    page.evaluate("document.body.scrollWidth <= innerWidth")
                )
                if current == "Journal":
                    page.get_by_role("link", name="About").press("Enter")
            expect(page.get_by_role("heading", level=1)).to_have_text(
                "About the journal"
            )
            for path in ("/blog.py", "/templates/home.html"):
                self.assertEqual(runtime["request"](url.netloc, path=path)[0], 404)

    def accounts(self):
        self.copy("issues")
        self.ada = secrets.token_hex(32)
        self.lin = secrets.token_hex(32)
        self.enterContext(
            patch.dict(os.environ, ISSUES_ADA_TOKEN=self.ada, ISSUES_LIN_TOKEN=self.lin)
        )

    def withheld(self, text):
        for value in (self.ada, self.lin, NOTE):
            self.assertFalse(value in text, "Private fixture value escaped.")

    def test_hidden_exports_and_local_documentation(self):
        self.accounts()
        self.guard()
        listing = json.loads(self.static("inspect", "issues.py", "--json"))
        self.assertEqual(listing["functions"], [])
        for command in (("design",), ("ui", "--preview")):
            self.withheld(self.static(*command, "create_issue", "--no-open", status=2))
        for target in ("issues.py", "."):
            with self.design(target) as url, self.browser.new_page() as page:
                project = api(url, "project")
                self.assertEqual(project["targets"], [])
                self.withheld(json.dumps(project))
                self.withheld(api(url, "open", target=0, status=409))
                page.goto(url.geturl())
                expect(page.locator("#empty h1")).to_be_visible()
                expect(page.locator("#tree button")).to_have_count(0)
                self.withheld(page.content())
                self.assertNotIn("create_issue", page.locator("body").inner_text())
        out = self.root.parent / "offline-docs"
        self.static("docs", ".", "--build", out)
        export = "".join(
            p.read_text(encoding="utf-8") for p in out.rglob("*") if p.is_file()
        )
        self.withheld(export)
        self.assertIn("Two private issue lists", export)
        self.assertNotIn("create_issue", export)

    def call(self, url, token, payload=None, path="/issues", status=200):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        body = json.dumps(payload) if payload is not None else None
        code, response = runtime["api_request"](url.netloc, path, body, **headers)
        self.assertEqual(code, status)
        self.withheld(response.decode())
        return json.loads(response) if status == 200 else response

    def test_live_issue_is_not_a_design_target(self):
        self.accounts()
        with self.dev() as url:
            self.call(url, None, status=403)
            self.call(url, self.lin, {"title": "Invalid", "_actor": "ada"}, status=400)
            issue = self.call(url, self.ada, {"title": "Owner-only task"})
            self.assertEqual(set(issue), {"issue_id", "title", "status", "revision"})
            self.assertEqual(self.call(url, self.lin), [])
            with self.design("issues.py") as static:
                listing = api(static, "project")
                self.assertEqual(listing["targets"], [])
                self.withheld(json.dumps(listing))
                self.assertNotIn(issue["title"], json.dumps(listing))
            close = {"issue_id": issue["issue_id"], "status": "closed", "revision": 1}
            path = "/issues/status"
            denied = self.call(url, self.lin, close, path, 403)
            self.assertNotIn(b"Owner-only task", denied)
            self.assertEqual(
                denied,
                self.call(url, self.lin, dict(close, issue_id="absent"), path, 403),
            )
            accepted = self.call(url, self.ada, close, path)
            self.assertTrue(accepted["applied"])
            stale = self.call(url, self.ada, dict(close, status="open"), path)
            self.assertEqual(
                stale,
                {"applied": False, "issue": dict(issue, status="closed", revision=2)},
            )
            self.assertTrue(self.call(url, self.ada, {}, "/issues/revoke"))
            self.call(url, self.ada, status=403)
            self.call(url, self.ada, dict(close, revision=2), path, 403)
            self.assertEqual(self.call(url, self.lin), [])

    def test_fixture_only_role_change(self):
        self.accounts()
        # Restrict the existing create/update operations inside the account lock.
        # A local test operator controls the role. No client can grant it.
        source = self.script.read_text(encoding="utf-8")
        self.assertEqual(source.count("        issue = "), 2)
        self.script.write_text(
            source.replace(
                "        issue = ",
                '        if _actor == "ada" and os.path.exists("ada-reader"):\n'
                "            raise PermissionError\n        issue = ",
            ),
            encoding="utf-8",
        )
        reader = self.root / "ada-reader"
        with self.dev() as url:
            issue = self.call(url, self.ada, {"title": "Check on Friday"})
            close = {"issue_id": issue["issue_id"], "status": "closed", "revision": 1}
            reader.touch()
            self.call(url, self.ada, {"title": "Second"}, status=403)
            self.call(url, self.ada, {"title": "Second", "role": "writer"}, status=400)
            self.call(url, self.ada, close, "/issues/status", 403)
            self.assertEqual(self.call(url, self.ada), [issue])
            self.assertEqual(self.call(url, self.lin), [])
            reader.unlink()
            result = self.call(url, self.ada, close, "/issues/status")
            self.assertEqual(
                result,
                {"applied": True, "issue": dict(issue, status="closed", revision=2)},
            )


if __name__ == "__main__":
    unittest.main()
