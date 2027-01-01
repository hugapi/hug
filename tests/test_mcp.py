"""Run against an installed wheel. The client never imports the application."""

import asyncio
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

SDK = importlib.util.find_spec("mcp") is not None
SERVER = [sys.executable, "-I", "-m", "hug._mcp"]

APP = '''import atexit, os
from pathlib import Path
from typing import Literal
from dataclasses import dataclass
import hug

print("import output", flush=True)
Path("imported").touch()
atexit.register(Path("closed").touch)
__all__ = ["calculate_shipping", "greet"]

@dataclass
class Quote:
    cost: float
    note: str | None
    _internal: str = "never export"

def calculate_shipping(weight: float, international: bool = False,
                       *, note: str | None = None, _private="local") -> Quote:
    """Calculate delivery cost.

    >>> calculate_shipping(10)
    """
    print("application output", flush=True)
    os.write(1, b"descriptor output\\n")
    with open("calls", "a") as calls:
        print(weight, file=calls)
    if weight < 0:
        raise RuntimeError("never export")
    return Quote(weight * (4.50 if international else 1.25), note)

@hug.example(name="Ada").returns("Hi Ada")
async def greet(name: str, prefix: Literal["Hi", "Hello"] = "Hi") -> str:
    return f"{prefix} {name}"

def _private():
    raise AssertionError

def helper():
    raise AssertionError

def actor(request: str):
    Path("provider").touch()

@hug.post("/save", provide={"_actor": actor})
def save(amount: int, *, _actor):
    raise AssertionError
'''


class MCP(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "tools.py"
        self.script.write_text(APP)

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_live_progress(self):
        self.script.write_text("""import atexit
from pathlib import Path
import hug
import time
atexit.register(Path("closed").touch)
def count(n:int)->int:
    hug.progress(0.25,"private observer message")
    end = time.monotonic()+4
    while not Path("continue").exists():
        if time.monotonic() > end:
            raise TimeoutError
        time.sleep(.02)
    for _ in hug.progress(range(n)):
        pass
    return n

async def work()->int:
    hug.progress(0.5,"secret")
    return 1
""")

        async def exercise():
            events = []

            async def record(progress, total, message):
                events.append((progress, total, message))
                (self.root / "continue").touch()

            async with self.session(".") as client:
                denied = await client.call_tool(
                    "count", {"n": "bad"}, progress_callback=record
                )
                self.assertTrue(denied.isError)
                self.assertFalse(events)
                result = await client.call_tool(
                    "count", {"n": 4}, progress_callback=record
                )
                self.assertFalse(result.isError, result)
                self.assertEqual(events, [(x, 1, None) for x in (0.25, 0.5, 0.75, 1)])
                events.clear()
                result = await client.call_tool("work", {}, progress_callback=record)
                self.assertFalse(result.isError, result)
                self.assertEqual(events, [(0.5, 1, None)])
                await client.call_tool("count", {"n": 4})
                self.assertEqual(events, [(0.5, 1, None)])
                events.clear()
                await client.call_tool("count", {"n": 10000}, progress_callback=record)
                self.assertLessEqual(len(events), 76)
                self.assertEqual(events, sorted(set(events)))
                self.assertEqual(events[-1], (1, 1, None))

        asyncio.run(exercise())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_cancelled_call_keeps_session_and_waits_for_cleanup(self):
        self.script.write_text("""import atexit, time
from pathlib import Path
from hug.extensions import check_cancelled
import hug

atexit.register(Path("closed").touch)

def slow()->int:
    hug.progress(.1)
    Path("started").touch()
    end = time.monotonic() + 3
    try:
        while time.monotonic() < end:
            check_cancelled()
            time.sleep(.01)
        Path("completed").touch()
        return 1
    finally:
        time.sleep(.1)
        Path("clean").touch()

def ready()->bool:
    return Path("clean").exists()
""")

        sync_source = self.script.read_text()
        async_source = sync_source.replace("def slow()", "async def slow()").replace(
            "time.sleep(.01)", "await asyncio.sleep(.01)"
        )

        async def exercise(subscribe):
            from mcp import McpError, types

            async def record(*args):
                pass

            async with self.session(".") as client:
                # Capture the SDK-assigned id before sending the only request.
                request_id = client._request_id
                pending = asyncio.create_task(
                    client.call_tool(
                        "slow", {}, progress_callback=record if subscribe else None
                    )
                )
                while not (self.root / "started").exists():
                    await asyncio.sleep(0.01)
                await client.send_notification(
                    types.ClientNotification(
                        types.CancelledNotification(
                            params=types.CancelledNotificationParams(
                                requestId=request_id
                            )
                        )
                    )
                )
                with self.assertRaises(McpError):
                    await pending
                result = await client.call_tool("ready", {})
                self.assertEqual(result.structuredContent, {"result": True})
                self.assertFalse((self.root / "completed").exists())

        composed_source = """import atexit, time
from concurrent.futures import CancelledError
from dataclasses import dataclass
from pathlib import Path
import hug
from hug.extensions import check_cancelled

atexit.register(Path("closed").touch)

@dataclass
class Item:
    value: int

def load() -> Item:
    Path("started").touch()
    end = time.monotonic() + 3
    while time.monotonic() < end:
        try:
            check_cancelled()
        except CancelledError:
            Path("clean").touch()
            return Item(1)
        time.sleep(.01)
    raise TimeoutError

@hug.mcp()
@hug.inject(item=load)
def slow(item: Item) -> int:
    Path("completed").touch()
    return item.value

@hug.mcp()
def ready() -> bool:
    return Path("clean").exists()
"""
        for kind, subscribe, source in (
            ("sync", False, sync_source),
            ("async", True, "import asyncio\n" + async_source),
            ("composed", True, composed_source),
        ):
            with self.subTest(kind=kind):
                self.script.write_text(source)
                for name in ("started", "clean", "closed", "completed"):
                    (self.root / name).unlink(missing_ok=True)
                asyncio.run(exercise(subscribe))

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_success_does_not_cancel_inherited_contexts(self):
        self.script.write_text("""import asyncio, atexit, threading, time
from pathlib import Path
import hug

atexit.register(Path("closed").touch)

def _report(name):
    try:
        hug.progress(.75, "private")
    except BaseException as exc:
        Path(name).write_text(type(exc).__name__)
    else:
        Path(name).write_text("ok")

def start()->int:
    def later():
        until = time.monotonic()+5
        while not Path("release").exists() and time.monotonic()<until:
            time.sleep(.01)
        _report("thread")
    threading.Thread(target=hug.effect_worker(later)).start()
    return 1

async def schedule()->int:
    async def later():
        until = time.monotonic()+5
        while not Path("release").exists() and time.monotonic()<until:
            await asyncio.sleep(.01)
        _report("async")
    asyncio.create_task(later())
    return 1
""")

        async def exercise():
            notifications = []

            async def record(*args):
                notifications.append(args)

            async with self.session(".") as client:
                for name in ("start", "schedule"):
                    result = await client.call_tool(name, {}, progress_callback=record)
                    self.assertEqual(result.structuredContent, {"result": 1})
                (self.root / "release").touch()
                for name in ("thread", "async"):
                    path = self.root / name
                    while not path.exists() or not path.stat().st_size:
                        await asyncio.sleep(0.01)
                    self.assertEqual(path.read_text(), "ok")
                await client.list_tools()
                self.assertFalse(notifications)

        asyncio.run(exercise())

    def launch(self, *args):
        return subprocess.run(
            [*SERVER, *args],
            cwd=self.root,
            input="",
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )

    def test_preview_without_import_or_sdk(self):
        for target in (".", "tools.py", "calculate_shipping", "tools.py:greet"):
            with self.subTest(target=target):
                p = self.launch(target, "--preview")
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("tools.py:", p.stdout)
                self.assertIn("excluded helper", p.stdout)
                self.assertIn("excluded actor", p.stdout)
                self.assertNotIn("tools.py:helper", p.stdout)
                self.assertNotIn("tools.py:actor", p.stdout)
        self.assertFalse((self.root / "imported").exists())

    def test_implicit_exports_and_explicit_pin(self):
        self.script.write_text(
            APP.replace('__all__ = ["calculate_shipping", "greet"]', "")
        )
        for args in (
            (".", "--explicit", "--preview"),
            ("tools.py", "--explicit", "--preview"),
            ("tools.py:_private",),
            ("tools.py:dataclass",),
        ):
            p = self.launch(*args)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(p.stdout, "")
        self.assertFalse((self.root / "imported").exists())
        p = self.launch("tools.py", "--preview")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("tools.py:helper", p.stdout)
        self.assertNotIn("tools.py:actor", p.stdout)
        p = self.launch(".", "--tool", "greet", "--preview")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("tools.py:calculate_shipping", p.stdout)

    @unittest.skipIf(SDK, "requires base-only installation")
    def test_missing_sdk_before_import(self):
        p = self.launch(".")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("hug[mcp-sdk]", p.stderr)
        self.assertFalse((self.root / "imported").exists())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_refuse_provider_and_registered_handler_even_by_name(self):
        self.script.write_text(
            APP.replace('__all__ = ["calculate_shipping", "greet"]', "")
        )
        for name in ("actor", "save"):
            p = self.launch("tools.py:" + name)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(name, p.stderr)
            self.assertEqual(p.stdout, "")
        self.assertFalse((self.root / "provider").exists())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_http_args_cannot_be_lost_by_tool(self):
        self.script.write_text("""import hug
from pathlib import Path

@hug.mcp()
@hug.get("/pay", args={"amount":hug.types.in_range(1,10)})
def pay(amount:int)->int:
    Path("invoked").touch()
    return amount
""")
        result = self.launch("tools.py")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("args=", result.stderr)
        self.assertFalse((self.root / "invoked").exists())

    @asynccontextmanager
    async def session(self, *args):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(
            command=SERVER[0], args=[*SERVER[1:], *args], cwd=self.root
        )
        with (self.root / "log").open("w") as log:
            async with (
                asyncio.timeout(20),
                stdio_client(server, errlog=log) as streams,
                ClientSession(*streams) as session,
            ):
                initialized = await session.initialize()
                self.assertEqual(initialized.serverInfo.name, "hug")
                yield session
        self.assertTrue((self.root / "closed").exists())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_multiple_converter_corrections(self):
        self.script.write_text("""import atexit
from pathlib import Path
import hug
atexit.register(Path("closed").touch)
@hug.type(error_text="Enter a number.")
def number(value):
    return int(value)
@hug.mcp()
def total(a: number, b: number) -> int:
    return a + b
""")

        async def exercise():
            async with self.session(".") as client:
                reply = await client.call_tool("total", {"a": "bad", "b": "bad"})
                self.assertTrue(reply.isError)
                self.assertEqual(
                    reply.content[0].text, "a: Enter a number. b: Enter a number."
                )

        asyncio.run(exercise())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_scalar_lists(self):
        self.script.write_text("""import atexit
from pathlib import Path
atexit.register(Path("closed").touch)
def total(values:list[int])->int:
    return sum(values)
""")

        async def exercise():
            async with self.session(".") as client:
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(
                    tool.inputSchema["properties"]["values"]["items"]["type"], "integer"
                )
                result = await client.call_tool("total", {"values": [3, 4]})
                self.assertEqual(result.structuredContent, {"result": 7})
                self.assertTrue(
                    (await client.call_tool("total", {"values": [True]})).isError
                )

        asyncio.run(exercise())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_sdk(self):
        async def exercise():
            async with self.session(".") as client:
                tools = (await client.list_tools()).tools
                self.assertEqual(
                    [t.name for t in tools], ["calculate_shipping", "greet"]
                )
                shipping, greet = tools
                self.assertEqual(shipping.description, "Calculate delivery cost.")
                self.assertIsNone(shipping.annotations)
                schema = shipping.inputSchema
                self.assertEqual(schema["required"], ["weight"])
                self.assertFalse(schema["additionalProperties"])
                fields = schema["properties"]
                self.assertEqual(set(fields), {"weight", "international", "note"})
                self.assertEqual(fields["weight"]["type"], "number")
                self.assertIs(fields["international"]["default"], False)
                self.assertEqual(fields["note"]["type"], ["string", "null"])
                self.assertIsNone(fields["note"]["default"])
                self.assertEqual(greet.inputSchema["examples"], [{"name": "Ada"}])
                self.assertEqual(
                    greet.inputSchema["properties"]["prefix"]["enum"], ["Hi", "Hello"]
                )
                self.assertNotIn("_internal", str(shipping.outputSchema))
                for name in ("actor", "save", "_private", "helper"):
                    self.assertTrue((await client.call_tool(name, {})).isError)
                for args in ({}, {"weight": "10"}, {"weight": 1, "_private": "attack"}):
                    refused = await client.call_tool(shipping.name, args)
                    self.assertTrue(refused.isError)
                    self.assertIsNone(refused.structuredContent)
                self.assertFalse((self.root / "calls").exists())
                failure = await client.call_tool(shipping.name, {"weight": -1})
                self.assertTrue(failure.isError)
                self.assertNotIn("never export", str(failure))
                self.assertIn("Check the outcome", failure.content[0].text)
                for extra, expected in (
                    ({}, 12.5),
                    ({"international": True, "note": None}, 45),
                ):
                    answer = await client.call_tool(
                        shipping.name, {"weight": 10, **extra}
                    )
                    self.assertFalse(answer.isError)
                    self.assertEqual(
                        answer.structuredContent,
                        {"result": {"cost": expected, "note": None}},
                    )
                    self.assertEqual(
                        json.loads(answer.content[0].text), answer.structuredContent
                    )
                answer = await client.call_tool(
                    greet.name, greet.inputSchema["examples"][0]
                )
                self.assertEqual(answer.structuredContent, {"result": "Hi Ada"})
                import hug

                reply = await hug.use.MCP(client).request("greet", name="Ada")
                self.assertEqual((reply.status_code, reply.data), (200, "Hi Ada"))
                self.assertTrue(
                    (
                        await client.call_tool(
                            greet.name, {"name": "Ada", "prefix": "Bye"}
                        )
                    ).isError
                )

        asyncio.run(exercise())
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 3)
        self.assertFalse((self.root / "provider").exists())
        log = (self.root / "log").read_text()
        for output in ("application output", "descriptor output", "import output"):
            self.assertIn(output, log)

    @unittest.skipUnless(
        SDK and importlib.util.find_spec("hug._stubs"),
        "requires MCP and stub resolution",
    )
    def test_adjacent_stub(self):
        self.script.write_text(
            'import atexit\nfrom pathlib import Path\natexit.register(Path("closed").touch)\ndef double(number): return number * 2\n'
        )
        self.script.with_suffix(".pyi").write_text(
            "def double(number: int) -> int: ...\n"
        )

        async def exercise():
            async with self.session("double") as client:
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(
                    tool.inputSchema["properties"]["number"]["type"], "integer"
                )
                value = await client.call_tool("double", {"number": 21})
                self.assertEqual(value.structuredContent, {"result": 42})

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
