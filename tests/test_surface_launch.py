"""Exercise one installed file through successive edits, including actual stdio."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

PLAIN = (
    Path(__file__).resolve().parents[1] / "examples/six_interfaces/app.py"
).read_text()
STACK = (
    """import hug

@hug.get()
@hug.cli("sum")
@hug.ui("desktop_add")
@hug.web("browser_add")
@hug.tui("terminal_add")
@hug.mcp("total")
"""
    + PLAIN
)
SPLIT = """import hug

@hug.get("/my_endpoint")
def my_endpoint():
    return "result"

@hug.cli("my_endpoint")
def my_cli_endpoint():
    return f"cli {my_endpoint()}"

@hug.mcp("my_endpoint")
def my_tool():
    return f"tool {my_endpoint()}"
"""
CORE = (
    SPLIT.replace('return "result"', "return core()").replace(
        "my_endpoint()}", "core()}"
    )
    + """
def core():
    return "result"
"""
)
SURFACES = ("run", "serve", "ui", "web", "tui", "mcp")


class SurfaceLaunch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "app.py"

    def launch(self, surface, *args, success=True):
        p = subprocess.run(
            [HUG, surface, "app.py", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            input="",
            timeout=20,
            check=False,
        )
        self.assertEqual(p.returncode == 0, success, p)
        return p

    def test_preview_and_pinning(self):
        marker = 'from pathlib import Path\nPath("imported").touch()\n'
        for source in (PLAIN, STACK, SPLIT, CORE):
            self.path.write_text(marker + source)
            summary = self.launch("inspect").stdout
            for surface in SURFACES:
                empty = source == SPLIT and surface in ("ui", "web", "tui")
                p = self.launch(surface, "--preview", success=not empty)
                if not empty:
                    self.assertIn(p.stdout.strip(), summary)
                self.assertIn("incomplete", summary)
                if source == PLAIN:
                    self.launch(surface, "--explicit", "--preview", success=False)
            self.assertFalse((self.root / "imported").exists())

    def test_direct_callback_is_not_a_public_operation(self):
        self.path.write_text("""import hug
from pathlib import Path
def record():
    Path("called").touch()
def handler():
    return hug.Response("ok", background=record)
""")
        result = subprocess.run(
            [HUG, "run", "app.py:record"],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("callback", result.stderr)
        self.assertFalse((self.root / "called").exists())

    def test_pin_preserves_destination_selection(self):
        self.path.write_text("""import hug
from pathlib import Path
Path("imported").touch()
@hug.cli()
def echo(on: str = "no"): return on
""")
        self.launch("run", "--explicit", "echo", "--on", "missing.sock", success=False)
        self.assertFalse((self.root / "imported").exists())
        result = subprocess.run(
            [HUG, "run", "--local", "app.py", "--explicit", "echo", "--on", "yes"],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result)
        self.assertEqual(result.stdout.strip(), "yes")

    def test_inferred_command_uses_option_metadata(self):
        self.path.write_text("""from typing import Annotated
import hug

def choose(profile: Annotated[str, hug.Option("-p")] = "default"):
    return profile
""")
        result = self.launch("run", "choose", "-p", "local")
        self.assertEqual(result.stdout.strip(), "local")
        self.assertIn("-p", self.launch("run", "choose", "--help").stdout)
        self.assertEqual(
            self.launch(
                "run", "--traceback", "choose", "--profile", "val"
            ).stdout.strip(),
            "val",
        )
        self.launch("run", "--explicit", "choose", "-p", "local", success=False)

    def test_mounted_commands_keep_separate_actor_providers(self):
        root = Path(__file__).resolve().parents[1] / "examples" / "inventory"
        for args, expected in (
            (["items", "set", "7", "3"], {"sku": 7, "stock": 3}),
            (["users", "list", "-s", "active"], ["Ada"]),
        ):
            result = subprocess.run(
                [HUG, "run", "app.py", *args],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result)
            self.assertEqual(json.loads(result.stdout), expected)

    def test_command_policy_applies_only_to_the_selected_entry(self):
        self.path.write_text("""import hug
def actor(request): return "local"
def fmt(value): return f"formatted {value}"
@hug.cli("one", output=fmt)
@hug.cli("two")
def shared(): return 1
@hug.cli("form", provide={"_actor": actor})
@hug.ui("/form", provide={"_actor": actor})
def form(*, _actor=None): return _actor
@hug.cli("blocked")
@hug.get("/protected", provide={"_actor": actor})
def protected(*, _actor=None): raise AssertionError
""")
        for name, expected in (("one", "formatted 1"), ("two", "1"), ("form", "local")):
            self.assertEqual(self.launch("run", name).stdout.strip(), expected)
        self.assertIn("provide=", self.launch("run", "blocked", success=False).stderr)

    def test_progression(self):
        for source, command, args, expected, path in (
            (PLAIN, "add", ["1", "2"], "3", "/add"),
            (STACK, "sum", ["1", "2"], "3", "/add"),
            (SPLIT, "my_endpoint", [], "cli result", "/my_endpoint"),
            (CORE, "my_endpoint", [], "cli result", "/my_endpoint"),
        ):
            with self.subTest(command=command, source=source):
                self.path.write_text(source)
                self.assertIn(command, self.launch("run").stdout)
                self.assertEqual(
                    self.launch("run", command, *args).stdout.strip(), expected
                )
                with server(self.root, "app.py", api=True) as host:
                    status, doc = api_request(host, "/openapi.json")
                    self.assertEqual(status, 200)
                    paths = json.loads(doc)["paths"]
                    self.assertIn(path, paths)
                    if source == PLAIN:
                        for route, result in (("/add", 3), ("/subtract", -1)):
                            self.assertIn("post", paths[route])
                            self.assertEqual(
                                api_request(host, route, '{"a":1,"b":2}'),
                                (200, str(result).encode()),
                            )
                        self.assertEqual(api_request(host, "/add", "{}")[0], 400)
                    else:
                        self.assertEqual(list(paths), [path])
                        self.assertIn("get", paths[path])
                        self.assertEqual(
                            api_request(host, path + ("?a=1&b=2" if args else "")),
                            (200, b"3" if args else b'"result"'),
                        )
                        for hidden in (
                            "/my_cli_endpoint",
                            "/my_tool",
                            "/subtract",
                            "/core",
                        ):
                            self.assertEqual(api_request(host, hidden)[0], 404)
                        self.launch("run", "subtract", "1", "2", success=False)
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(api_request(host, "/my_endpoint"), (200, b'"result"'))
            self.assertEqual(api_request(host, "/my_cli_endpoint")[0], 404)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp-sdk]")
    def test_protocol(self):
        for source, names, values in (
            (PLAIN, ["add", "subtract"], [3, -1]),
            (STACK, ["total"], [3]),
            (SPLIT, ["my_endpoint"], ["tool result"]),
            (CORE, ["my_endpoint"], ["tool result"]),
        ):
            self.path.write_text(
                'import os\nos.write(1,b"import banner\\n")\n' + source
            )
            requests = [
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "hug-test", "version": "1"},
                    },
                },
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
            ]
            for i, name in enumerate([*names, "unknown"]):
                requests.append(
                    {
                        "id": 3 + i,
                        "method": "tools/call",
                        "params": {
                            "name": name,
                            "arguments": {"a": 1, "b": 2}
                            if source in (PLAIN, STACK)
                            else {},
                        },
                    }
                )
            results = asyncio.run(self.exchange(requests))
            self.assertEqual(results[1]["serverInfo"]["name"], "hug")
            self.assertEqual([t["name"] for t in results[2]["tools"]], names)
            for i, value in enumerate(values):
                self.assertEqual(results[3 + i]["structuredContent"], {"result": value})
            self.assertTrue(results[3 + len(names)]["isError"])
        self.launch("mcp", "--tool", "core", "--preview", success=False)

    async def exchange(self, requests):
        process = await asyncio.create_subprocess_exec(
            str(HUG),
            "mcp",
            "app.py",
            cwd=self.root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )
        results = {}
        try:
            async with asyncio.timeout(20):
                for request in requests:
                    line = json.dumps({"jsonrpc": "2.0", **request}) + "\n"
                    process.stdin.write(line.encode())
                    await process.stdin.drain()
                    if "id" in request:
                        reply = json.loads(await process.stdout.readline())
                        self.assertEqual(reply["jsonrpc"], "2.0")
                        self.assertEqual(reply["id"], request["id"])
                        results[reply["id"]] = reply["result"]
                process.stdin.close()
                self.assertEqual(await process.stdout.read(), b"")
                self.assertIn(b"import banner", await process.stderr.read())
                self.assertEqual(await process.wait(), 0)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        return results

    def test_protected_wrapper(self):
        self.path.write_text("""from pathlib import Path
import hug

def core(a: int) -> int: return a

def identity(request):
    raise PermissionError

@hug.get("/protected",provide={"_actor": identity})
def protected(a: int, _actor=None) -> int:
    Path("called").touch()
    return core(a)
""")
        with server(self.root, "app.py", api=True) as host:
            self.assertIn(api_request(host, "/protected?a=1")[0], (401, 403))
            self.assertEqual(api_request(host, "/core", '{"a":1}')[0], 404)
        self.assertEqual(self.launch("run", "core", "2").stdout.strip(), "2")
        for surface in ("run", "ui", "web", "tui", "mcp"):
            preview = self.launch(surface, "--preview").stdout
            self.assertIn("app.py:core", preview)
            self.assertNotIn("app.py:identity", preview)
            self.assertNotIn("app.py:protected", preview)
        self.launch("run", "protected", "2", success=False)
        self.assertFalse((self.root / "called").exists())
