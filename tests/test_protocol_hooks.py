"""A text protocol exercises public APIs without installing any adapter."""

import asyncio
import tempfile
import unittest
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from hug.asgi import Application

import hug
from hug import extensions as ext


@dataclass
class Message:
    text: str
    _private: "Unknown"  # noqa: F821 - private annotations stay unresolved


class ProtocolHooks(unittest.IsolatedAsyncioTestCase):
    async def test_partial_preserves_adapter_policy(self):
        import sys
        from functools import partial

        module = ModuleType("redacting_command")
        with patch.dict(sys.modules, {module.__name__: module}):
            exec(  # noqa: S102 - isolated literal registration fixture
                "import hug\n"
                "calls = []\n"
                "@hug.cli(output=lambda value: 'redacted')\n"
                "def report(value: str):\n"
                "    calls.append(value)\n"
                "    return value\n",
                vars(module),
            )
            operation = partial(module.report, "private")
            with self.assertRaisesRegex(ValueError, "binding policy"):
                ext.invoke(operation)
            with self.assertRaisesRegex(ValueError, "binding policy"):
                async with ext.invocation(operation, {}):
                    self.fail("Policy must be checked before dispatch")
            self.assertEqual(module.calls, [])

            def square(value: int):
                return value * value

            self.assertEqual(ext.invoke(partial(square, 3)), 9)

    async def test_private_lifetime(self):
        events = []

        @asynccontextmanager
        async def principal(request):
            if not request.authorization:
                raise PermissionError
            try:
                yield request.authorization
            finally:
                events.append("released")

        async def lines(count: int, _member):
            try:
                for _ in range(count):
                    yield Message(_member, "hidden")
            finally:
                events.append("closed")

        def stream(auth):
            return ext.invocation(
                lines, {"count": 2}, provide={"_member": principal}, authorization=auth
            )

        with self.assertRaises(PermissionError):
            async with stream(None):
                self.fail()
        async with stream("test") as results:
            record = await anext(results)
            self.assertEqual(ext.record_fields(Message), {"text": str})
            self.assertEqual(ext.read_field(record, "text"), "test")
            with self.assertRaises(ValueError):
                ext.read_field(record, "_private")
        self.assertEqual(events, ["closed", "released"])
        with self.assertRaises(ValueError):
            async with ext.invocation(lines, {"_member": "forged"}):
                self.fail()

    async def test_mount(self):
        async def echo(scope, receive, send):
            await send({"type": "http.response.start", "status": 202})
            await send({"type": "http.response.body", "body": b"hello"})

        app = Application(
            ModuleType("messages"), host="example", protocols={"/echo": echo}
        )
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        await incoming.put({"type": "lifespan.startup"})
        lifespan = asyncio.create_task(
            app({"type": "lifespan"}, incoming.get, outgoing.put)
        )
        self.assertEqual((await outgoing.get())["type"], "lifespan.startup.complete")
        try:
            for host, origin, status in (
                (b"other", None, 403),
                (b"example", b"http://elsewhere", 403),
                (b"example", None, 202),
            ):
                headers = [(b"host", host)]
                if origin:
                    headers.append((b"origin", origin))
                await app(
                    {
                        "type": "http",
                        "path": "/echo",
                        "headers": headers,
                        "method": "POST",
                    },
                    incoming.get,
                    outgoing.put,
                )
                self.assertEqual((await outgoing.get())["status"], status)
                await outgoing.get()
        finally:
            await incoming.put({"type": "lifespan.shutdown"})
            await lifespan

    def test_static_sources_and_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "greet.py"
            path.write_text(
                "raise RuntimeError()\ndef greet(name: str) -> str: return name\n"
            )
            source, parts, _load = next(ext.application_sources(directory))
            self.assertEqual(parts, ("greet",))
            self.assertEqual(ext.interface_review(source), {"greet": "read"})
            stub = path.with_suffix(".pyi")
            stub.write_text("def greet(name: str) -> str: ...")

            class Echo:
                def __init__(self):
                    hug.use.bind_contract(self, stub, self.send)

                def send(self, operation, values):
                    return hug.use.Response(values["name"], 200, {})

            hook = ext.Hook("example", ext.Kind.TRANSPORT, "Echo", "example:Echo")
            with (
                patch.object(ext, "inventory", return_value=((hook,), [])),
                patch.object(
                    ext, "import_module", return_value=type("Demo", (), {"Echo": Echo})
                ),
            ):
                client = hug.use.Echo()
                self.assertEqual(client.greet("Ada"), "Ada")
                with self.assertRaises(TypeError):
                    client.greet(3)

    async def test_request_scope(self):
        events = []

        @hug.provider(scope="request")
        @asynccontextmanager
        async def actor(request):
            events.append(request.authorization)
            try:
                yield request.authorization
            finally:
                events.append("closed")

        def echo(_actor) -> str:
            return _actor

        async def run():
            async with ext.invocation(echo, {}, provide={"_actor": actor}) as value:
                return value

        async with ext.protocol_request("alice"):
            self.assertEqual(await asyncio.gather(run(), run()), ["alice", "alice"])
        async with ext.protocol_request("bob"):
            self.assertEqual(await run(), "bob")
        self.assertEqual(events, ["alice", "closed", "bob", "closed"])

    async def test_provider_boundary(self):
        @hug.provider(scope="application")
        def singleton():
            raise AssertionError

        def echo(_actor) -> str:
            return _actor

        with self.assertRaises(ValueError):
            async with ext.invocation(echo, {}, provide={"_actor": singleton}):
                self.fail()
        async with ext.protocol_request("alice"):
            with self.assertRaises(PermissionError):
                async with ext.invocation(
                    echo,
                    {},
                    authorization="bob",
                    provide={"_actor": lambda req: req.authorization},
                ):
                    self.fail()

    def test_conflicting_mount(self):
        for path in ("/echo", "/{item}"):
            app = hug.Group()

            @app.get(path)
            def existing() -> str:
                return "ok"

            with self.assertRaisesRegex(ValueError, "Duplicate protocol path"):
                Application(app, host="example", protocols={"/echo": existing})
