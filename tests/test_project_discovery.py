"""Installed directory commands. Never import the application into the test runner."""

import asyncio
import importlib.util
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

SHOP = Path(__file__).resolve().parents[1] / "examples/shop"


class Discovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def cli(self, *args, success=True):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result)
        return result.stdout if success else result.stderr

    def write(self, file, body):
        path = self.root / file
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(body)
        return path

    def test_static_boundaries(self):
        body = 'open("imported","w")\ndef show(): return 1\n'
        for file in (
            "one.py",
            "billing/a.py",
            "billing/b.py",
            "billing/x/y.py",
            "billing/x/z/private.py",
            "hidden/item.py",
            "_private.py",
            "tests/file.py",
            "src/pkg/__init__.py",
            "venv/file.py",
        ):
            self.write(file, body)
        self.write(".hugignore", "hidden/\n!hidden/item.py\nbilling/*.py\n")
        self.write("billing/.hugignore", "!a.py\n!b.py\n")
        self.write(
            "pyproject.toml",
            '[tool.hug.discovery]\nexclude=["billing/b.py"]\nstop=["billing/*/"]\nmax_depth=1\n',
        )

        def paths(*flags):
            plan = json.loads(self.cli("inspect", ".", "--discovery", "--json", *flags))
            return {m["file"]: m["namespace"] for m in plan["modules"]}

        self.assertEqual(set(paths()), {"one.py", "billing/a.py"})
        self.assertEqual(
            paths("--depth", "4"),
            {
                "one.py": ["one"],
                "billing/a.py": ["billing", "a"],
                "billing/x/y.py": ["billing", "x", "y"],
                "src/pkg/__init__.py": ["pkg"],
            },
        )
        self.assertEqual(paths("--no-recursive"), {"one.py": ["one"]})
        self.assertFalse(paths("--exclude", "one.py", "--exclude", "billing/"))
        for cmd in ("run", "serve", "dev", "ui", "web", "tui", "mcp", "docs", "list"):
            self.cli(cmd, ".", "--preview")
        self.cli("docs", ".", "--build", "site")
        self.assertFalse((self.root / "imported").exists())

    def test_shop(self):
        shutil.copytree(SHOP, self.root, dirs_exist_ok=True)
        self.assertEqual(
            self.cli("run", ".", "billing", "invoices", "create", "50").strip(), "50.0"
        )
        self.assertIn(
            "create",
            self.cli("completion", "--", "run", ".", "billing", "invoices", "cr"),
        )
        for target, prefix in ((".", "/billing"), ("billing/", "")):
            path = prefix + "/invoices/create"
            with server(self.root, target, api=True) as host:
                status, data = api_request(host, path, b'{"amount":50}')
                self.assertEqual((status, json.loads(data)), (200, 50))
                self.assertIn(
                    path, json.loads(api_request(host, "/openapi.json")[1])["paths"]
                )
        self.write(
            "billing/invoices.py",
            'import hug\n@hug.get("/special")\ndef special():return 1\ndef plain():return 2\n',
        )
        with server(self.root, ".", api=True) as host:
            self.assertEqual(api_request(host, "/special")[0], 200)
            self.assertEqual(
                api_request(host, "/billing/invoices/plain", b"{}")[0], 404
            )
            self.assertEqual(
                api_request(host, "/billing/payments/pay", b'{"amount":5}')[0], 200
            )
        self.assertIn("2", self.cli("run", ".", "billing", "invoices", "plain"))
        self.cli(
            "run", ".", "--explicit", "billing", "invoices", "plain", success=False
        )

    def test_relative_and_mounted(self):
        self.write("src/pkg/_local.py", "VALUE=9")
        self.write(
            "src/pkg/work.py", "from ._local import VALUE\ndef read():return VALUE"
        )
        self.assertEqual(self.cli("run", ".", "pkg", "work", "read").strip(), "9")
        self.write(
            "src/pkg/groups.py",
            'import hug\ng=hug.Group("staff")\n@g.cli("list",aliases=["ls"])\ndef people():return "team"\n',
        )
        self.write(
            "src/pkg/__init__.py", "import hug\nfrom .groups import g\nhug.mount(g)"
        )
        self.assertEqual(self.cli("run", ".", "pkg", "staff", "ls").strip(), "team")

    def test_collision_and_rebinding(self):
        body = 'open("imported","w")\ndef call():return 1\n'
        self.write("a_b.py", body)
        other = self.write("a/b.py", body)
        err = self.cli("mcp", ".", success=False)
        for source in ("a_b.py", "a/b.py", "a_b_call"):
            self.assertIn(source, err)
        self.assertFalse((self.root / "imported").exists())
        other.unlink()
        self.write("a_b.py", 'def call():pass\ncall=lambda: open("called","w")')
        self.cli("run", ".", "a_b", "call", success=False)
        self.assertFalse((self.root / "called").exists())

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp]")
    def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        shutil.copytree(SHOP, self.root, dirs_exist_ok=True)
        preview = self.cli("mcp", ".", "--preview")

        async def check():
            params = StdioServerParameters(
                command=str(HUG), args=["mcp", "."], cwd=self.root
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                names = [t.name for t in (await client.list_tools()).tools]
                self.assertEqual(len(names), 5)
                for name in names:
                    self.assertIn(name, preview)
                reply = await client.call_tool(
                    "billing_invoices_create", {"amount": 50}
                )
                self.assertEqual(reply.structuredContent, {"result": 50})

        asyncio.run(check())

    def test_reload(self):
        for dev in (True, False):
            with (
                self.subTest(dev=dev),
                server(
                    self.root, ".", api=True, dev=dev, api_options=("--watch",)
                ) as host,
            ):

                def wait(path, expected):
                    deadline = time.monotonic() + 6
                    while time.monotonic() < deadline:
                        try:
                            status, data = api_request(host, path, b"{}")
                            if expected is None and status in (404, 503):
                                return
                            if status == 200 and json.loads(data) == expected:
                                return
                        except OSError:
                            pass
                        time.sleep(0.06)
                    self.fail(f"Did not observe {expected} at {path}")

                self.write("_amount.py", "value=1")
                body = "from _amount import value\ndef read():return value"
                entry = self.write("new.py", body)
                wait("/new/read", 1)
                self.write("_amount.py", "value=2")
                wait("/new/read", 2)
                entry.write_text("def broken(")
                wait("/new/read", None)
                entry.write_text(body)
                wait("/new/read", 2)
                entry = entry.rename(self.root / "moved.py")
                wait("/moved/read", 2)
                wait("/new/read", None)
                rule = self.write(".hugignore", "moved.py")
                wait("/moved/read", None)
                rule.unlink()
                wait("/moved/read", 2)
                config = self.write(
                    "pyproject.toml", '[tool.hug.discovery]\nexclude=["moved.py"]'
                )
                wait("/moved/read", None)
                config.unlink()
                wait("/moved/read", 2)
                entry.unlink()
                wait("/moved/read", None)
