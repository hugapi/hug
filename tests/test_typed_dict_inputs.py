"""Exercise the installed explorer through the CLI and local HTTP adapter."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from unittest.mock import patch

import hug
import installed
from test_runtime import HUG, api_request, server


@unittest.skipUnless(os.name == "posix", "uses a symlinked disposable installation")
class TypedDictInputs(unittest.TestCase):
    def setUp(self):
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory()))
        prefix = self.cwd / "env"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(prefix)
        self.python = str(prefix / "bin/python")
        site = (
            prefix
            / "lib"
            / f"python{sys.version_info.major}.{sys.version_info.minor}"
            / "site-packages"
        )
        site.mkdir(parents=True, exist_ok=True)
        self.site = site
        installed.link(site)
        package = site / "ticketkit"
        package.mkdir()
        (package / "__init__.py").write_text("""
from pathlib import Path
Path('imported').touch()
def book(order):
    Path('called').touch()
    assert type(order) is dict
    return order
def edit(order=None, **extras):
    Path('called').touch()
    return order
""")
        (package / "__init__.pyi").write_text("""
from .models import Order as Request
def book(order: 'Request') -> Request: ...
def edit(order: Request = ..., **extras): ...
""")
        (package / "models.pyi").write_text("""
import typing as t
from typing import Required as Needed
class Order(t.TypedDict, total=False):
    count: Needed[int]
    labels: list[str]
    paid: bool
    note: str | None
    mode: t.Literal['pickup', 'post']
    price: float
raise AssertionError
""")
        (site / "inlinekit.py").write_text("""
from typing import NotRequired, TypedDict
from pathlib import Path
Path('imported').touch()
class Ticket(TypedDict):
    name: str
    count: NotRequired[int]
class Customer:
    def __init__(self):
        Path('constructed').touch()
class Unsupported(TypedDict):
    customer: Customer
class Private(TypedDict):
    password: str
Legacy = TypedDict("Legacy", {"count": int})
def legacy(ticket: Legacy): pass
def show(ticket: Ticket): return ticket['name']
def custom(ticket: Unsupported): pass
def hidden(ticket: Private): pass
def batch(ticket: list[Ticket]): pass
""")
        self.enterContext(patch.dict(os.environ, HUG_STUB_PATH=""))

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.cwd,
            env=dict(os.environ, HUG_PYTHON=self.python),
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_direct_and_imported(self):
        text = self.cli("inspect", "inlinekit.show")
        self.assertIn("name · str · required", text)
        self.assertIn("count · NotRequired[int] · optional", text)
        form = json.loads(self.cli("inspect", "ticketkit.book", "--json"))
        (field,) = form["parameters"]
        self.assertEqual(field["control"], "json")
        self.assertTrue(field["typed_dict"]["count"]["required"])
        self.assertFalse(field["typed_dict"]["note"]["required"])
        self.assertFalse((self.cwd / "imported").exists())
        self.assertEqual(
            self.cli(
                "run", "inlinekit.show", '{"name":"Lee"}', "--trust-library"
            ).strip(),
            "Lee",
        )
        order = {
            "count": 2,
            "labels": ["blue"],
            "paid": False,
            "note": None,
            "mode": "post",
            "price": 1.5,
        }
        result = self.cli(
            "run", "ticketkit.book", json.dumps(order), "--trust-library", "--json"
        )
        self.assertEqual(json.loads(result)["result"], order)

    def test_invalid_before_import(self):
        for raw, message in (
            ("[]", "JSON object"),
            ("bad", "JSON object"),
            ("{}", "required key count"),
            ('{"count":true}', "count"),
            ('{"count":2,"count":1}', "distinct"),
            ('{"count":1,"labels":[2]}', "labels[0]"),
            ('{"count":1,"mode":"bad"}', "choices"),
            ('{"count":2,"price":1e999}', "float"),
            ('{"count":1,"unexpected":0}', "declared"),
        ):
            with self.subTest(raw=raw):
                self.assertIn(
                    message,
                    self.cli("run", "ticketkit.book", raw, "--trust-library", status=2),
                )
        self.assertFalse((self.cwd / "imported").exists())
        self.cli(
            "run",
            "ticketkit.edit",
            "--extras",
            '{"order":{}}',
            "--trust-library",
            status=2,
        )
        self.assertFalse((self.cwd / "called").exists())

    def test_unsupported(self):
        for name in ("custom", "hidden", "batch", "legacy"):
            message = self.cli(
                "run", f"inlinekit.{name}", "{}", "--trust-library", status=2
            )
            self.assertIn("wrapper", message)
            self.assertNotIn("password", message)
        self.assertFalse((self.cwd / "imported").exists())
        self.assertFalse((self.cwd / "constructed").exists())

    def test_http(self):
        with (
            patch.object(sys, "executable", self.python),
            server(
                self.cwd,
                "ticketkit.book",
                api=True,
                api_options=["--expose-library", "--trust-library"],
            ) as host,
        ):
            schema = json.loads(api_request(host, "/openapi.json")[1])
            request = schema["paths"]["/book"]["post"]["requestBody"]
            self.assertEqual(
                request["content"]["application/json"]["schema"]["properties"]["order"][
                    "type"
                ],
                "object",
            )
            record = request["content"]["application/json"]["schema"]["properties"][
                "order"
            ]
            self.assertEqual(record["required"], ["count"])
            self.assertIs(record["additionalProperties"], False)
            properties = record["properties"]
            self.assertEqual(properties["count"], {"type": "integer"})
            self.assertEqual(
                properties["labels"], {"type": "array", "items": {"type": "string"}}
            )
            self.assertEqual(properties["note"]["type"], ["string", "null"])
            self.assertEqual(properties["mode"]["enum"], ["pickup", "post"])
            for body in ('{"order":"{}"}', '{"order":{}}', '{"order":{"count":"bad"}}'):
                code, response = api_request(host, "/book", body)
                self.assertEqual(code, 400, response)
            self.assertFalse((self.cwd / "called").exists())
            self.assertEqual(
                api_request(host, "/book", '{"order":{"count":1}}'),
                (200, b'{"count":1}'),
            )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp-sdk]")
    def test_mcp_object_schema(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        # Isolated library lookup does not run site initialization hooks.
        # Share installed dependencies without making the project importable.
        for entry in Path(hug.__file__).parent.parent.iterdir():
            if entry not in installed.FOLDERS and (
                entry.is_dir() or entry.suffix == ".py"
            ):
                (self.site / entry.name).symlink_to(
                    entry, target_is_directory=entry.is_dir()
                )

        async def exercise():
            params = StdioServerParameters(
                command=str(HUG),
                args=["mcp", "ticketkit.book", "--expose-library", "--trust-library"],
                cwd=self.cwd,
                env={"HUG_PYTHON": self.python},
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                (tool,) = (await client.list_tools()).tools
                record = tool.inputSchema["properties"]["order"]
                self.assertEqual(record["required"], ["count"])
                self.assertEqual(
                    record["properties"]["note"]["type"], ["string", "null"]
                )
                self.assertFalse((self.cwd / "imported").exists())
                invalid = await client.call_tool("book", {"order": {"count": False}})
                self.assertTrue(invalid.isError)
                self.assertFalse((self.cwd / "called").exists())
                order = {"count": 2, "note": None}
                valid = await client.call_tool("book", {"order": order})
                self.assertFalse(valid.isError, valid)
                self.assertEqual(valid.structuredContent, {"result": order})

        asyncio.run(exercise())
