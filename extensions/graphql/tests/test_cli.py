import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import httpx


class Commands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "examples",
            self.root,
            dirs_exist_ok=True,
        )

    def command(self, *args, status=0):
        result = subprocess.run(
            ["hug", *args],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout

    def test_static(self):
        (self.root / "danger.py").write_text(
            'raise AssertionError("import")\n__all__=["ok","unclear"]\ndef ok(v:int)->int:return v\ndef unclear()->int:return save()\ndef hidden()->int:return 0\n'
        )
        for args in ((".", "--preview"), ("inspect", "."), ("check", ".")):
            report = json.loads(self.command("graphql", *args))
            self.assertFalse(report["executed"])
            modules = {Path(m["path"]).name: m for m in report["modules"]}
            self.assertEqual(
                modules["danger.py"]["candidates"], {"ok": "read", "unclear": "unknown"}
            )
            self.assertEqual(len(modules["benefit.py"]["declarations"]), 2)
        for args in (
            ("schema", "inventory.py", "--preview"),
            ("--port", "8000", "inventory.py", "--preview"),
        ):
            report = json.loads(self.command("graphql", *args))
            self.assertEqual(len(report["modules"]), 1)
        self.assertIn("graphql", self.command("extensions", "completion", "bash"))
        self.assertIn("--explicit", self.command("graphql", "docs"))
        (self.root / "pyproject.toml").write_text(
            '[tool.hug.extensions]\ndisabled=["hug-graphql"]'
        )
        self.assertNotIn("hug-graphql", self.command("extensions", "list"))
        self.command("graphql", "schema", "inventory.py", status=1)

    def test_static_duplicate(self):
        (self.root / "duplicate.py").write_text(
            'raise AssertionError("import")\nfrom hug_graphql import query\n@query(name="same")\ndef first()->int:return 1\n@query(name="same")\ndef second()->int:return 2\n'
        )
        self.command("graphql", "check", "duplicate.py", status=1)

    def test_project(self):
        (self.root / ".hugignore").write_text("ignored.py\n")
        (self.root / "ignored.py").write_text("raise AssertionError('ignored')\n")
        pkg = self.root / "shop"
        pkg.mkdir()
        (pkg / "__init__.py").touch()
        (pkg / "read.py").write_text(
            "def ping():return 2\ndef write()->int:return save()\n"
        )
        (pkg / "read.pyi").write_text("def ping()->int: ...\n")
        (pkg / "price.py").write_text(
            'def double(price:int)->int:\n    """Quote two items."""\n    return price*2\n'
        )
        self.assertIn("shop_price_double", self.command("graphql", "schema", "."))
        self.assertIn("shop_read_ping", self.command("graphql", "schema", "."))
        self.assertIn("ping", self.command("graphql", "schema", "shop"))
        self.assertNotIn("ping", self.command("graphql", "schema", ".", "--explicit"))
        self.assertNotIn("write", self.command("graphql", "schema", "."))
        for name in ("inventory", "benefit"):
            sdl = self.command("graphql", "schema", name + ".py")
            self.assertEqual(sdl, (self.root / (name + ".graphql")).read_text())
            self.command("graphql", "diff", name + ".graphql", name + ".py")
        self.assertIn(
            "REMOVED",
            self.command(
                "graphql", "diff", "inventory.graphql", "benefit.py", status=1
            ),
        )

    def test_deprecation_diff(self):
        (self.root / "baseline.graphql").write_text("type Query { welcome: String! }")
        (self.root / "welcome.py").write_text(
            'from hug_graphql import query\n@query(deprecated="Use hello")\ndef welcome()->str:return "hi"\n'
        )
        report = self.command("graphql", "diff", "baseline.graphql", "welcome.py")
        self.assertIn("DEPRECATED Query.welcome", report)

    def serve(self, *args):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        proc = subprocess.Popen(
            ["hug", *args, "--port", str(port)],
            cwd=self.root,
            start_new_session=True,
            stderr=subprocess.PIPE,
            text=True,
        )

        def stop():
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(8)
            proc.stderr.close()

        self.addCleanup(stop)
        url = f"http://127.0.0.1:{port}"
        for _ in range(150):
            if proc.poll() is not None:
                self.fail(proc.stderr.read())
            try:
                httpx.get(url + "/graphql", timeout=1)
                return url
            except httpx.ConnectError:
                time.sleep(0.04)
        self.fail("listener did not start")

    def test_cli(self):
        for args in (
            ("serve", "--interface", "graphql", "inventory.py"),
            ("dev", "--interface", "graphql", "inventory.py"),
            ("graphql", "."),
        ):
            url = self.serve(*args)
            self.assertEqual(httpx.get(url + "/graphql").status_code, 405)
            if args[0] != "graphql":
                self.assertTrue(httpx.get(url + "/ready").json())
            result = httpx.post(
                url + "/graphql",
                headers={"authorization": "reader"},
                json={"query": "{products(first:1){name reviews{stars}}}"},
            )
            self.assertEqual(
                result.json(),
                {"data": {"products": [{"name": "Box 0", "reviews": [{"stars": 1}]}]}},
            )
            if args[0] == "graphql":
                self.assertEqual(
                    httpx.post(
                        url + "/graphql",
                        headers={"authorization": "demo"},
                        json={"query": "{benefit_plans{providers{name}}}"},
                    ).json()["data"]["benefit_plans"][0]["providers"][0]["name"],
                    "Oak Clinic",
                )

    @unittest.skipUnless(
        os.getenv("HUG_GRAPHQL_BROWSER"), "Opt in with HUG_GRAPHQL_BROWSER"
    )
    def test_browser(self):
        from playwright.sync_api import sync_playwright

        url = self.serve("graphql", "inventory.py", "--ide")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ["HUG_GRAPHQL_BROWSER"], headless=True
            )
            page = browser.new_page()
            page.goto(url + "/graphql")
            page.get_by_label("Authorization").fill("reader")
            page.get_by_label("Operation").fill("{ products(first:1){ name } }")
            page.keyboard.press("Control+Enter")
            page.get_by_text("Box 0", exact=False).wait_for(timeout=5000)
            browser.close()

    def test_namespace_import(self):
        (self.root / "namespace.py").write_text(
            "from hug_graphql import graphql\nimport hug_graphql\n@graphql.query()\ndef first()->int:return 1\n@hug_graphql.graphql.query()\ndef second()->int:return 2\n"
        )
        report = json.loads(self.command("graphql", "inspect", "namespace.py"))
        self.assertEqual(len(report["modules"][0]["declarations"]), 2)
        for args in (
            ("serve", "inventory.py", "--interface", "graphql"),
            ("dev", "--interface=graphql", "inventory.py"),
        ):
            self.assertFalse(json.loads(self.command(*args, "--preview"))["executed"])
