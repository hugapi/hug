"""The wheel's read-only MCP tool uses no application or worker process."""

import asyncio
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ProjectTools(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "pyproject.toml").write_text("""[tool.hug.commands.task.prepare]
args=["private argument"]
[tool.hug.commands.task.publish]
depends=["prepare"]
""")
        (self.root / "app.py").write_text("""from pathlib import Path
import hug
Path("imported").touch()
@hug.task()
def prepare(value:str): pass
""")
        self.cli = str(Path(sys.executable).with_name("hug"))

    def command(self, *args):
        return subprocess.check_output(
            [self.cli, *args], cwd=self.root, text=True, timeout=10
        )

    def tearDown(self):
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / ".hug-tasks").exists())

    def test_review(self):
        self.assertIn(
            "task_plan",
            self.command("mcp", "--extension", "hug-tasks", "--explicit", "--preview"),
        )
        self.assertIn(
            "argument counts",
            json.loads(self.command("extensions", "docs", "hug-tasks"))["task_plan"],
        )
        info = json.loads(
            self.command("extensions", "inspect", "Hug_Tasks", "--source", "app.py")
        )
        self.assertIn("repeatability", info[0]["decorators"][0]["description"])

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_installed_tool(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise():
            server = StdioServerParameters(
                command=self.cli,
                args=["mcp", "--extension", "hug-tasks", "--explicit"],
                cwd=self.root,
            )
            async with (
                asyncio.timeout(18),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                self.assertEqual(
                    [t.name for t in (await client.list_tools()).tools], ["task_plan"]
                )
                result = await client.call_tool("task_plan", {"name": "publish"})
                self.assertFalse(result.isError, result)
                self.assertNotIn("private argument", str(result))
                calls = json.loads(result.structuredContent["result"])
                self.assertEqual([c["name"] for c in calls], ["prepare", "publish"])
                self.assertEqual(calls[0]["arguments"], 1)
                self.assertTrue(
                    (await client.call_tool("task_plan", {"name": "unknown"})).isError
                )

        asyncio.run(exercise())
