"""Client behavior on a real SDK connection with local, explicit tools."""

import asyncio
import importlib.util
import unittest
from datetime import time, timedelta


def connect(app, **options):
    from hug import MCPClient

    return MCPClient(app, **options)


@unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp-sdk]")
class ClientParity(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_typed_form_reply(self):
        from mcp.types import ElicitResult
        from typing_extensions import TypedDict

        from hug import MCP

        class Age(TypedDict):
            age: int

        app = MCP()

        @app.tool
        async def age() -> int:
            result = await app.elicit(message="Age?", response_type=Age)
            return result.data["age"]

        async def answer(ctx, params):
            self.assertEqual(params.requestedSchema["required"], ["age"])
            return ElicitResult(action="accept", content={"age": 42})

        async with connect(app, elicitation_callback=answer) as client:
            self.assertEqual((await client.call_tool("age")).data, 42)

    async def test_declared_mcp_wall_times_round_trip(self):
        from datetime import UTC, datetime

        from pydantic import BaseModel
        from typing_extensions import TypedDict

        from hug import MCP

        class Reading(BaseModel):
            stamp: datetime
            clock: time

        app = MCP()

        @app.tool
        def read() -> Reading:
            return Reading(stamp=datetime(2024, 1, 1, 12), clock=time(1, 2))

        @app.tool
        def instant() -> datetime:
            return datetime(2024, 1, 1, 12, tzinfo=UTC)

        class Schedule(TypedDict):
            clock: time
            stamp: datetime

        @app.tool
        def schedule() -> Schedule:
            return {"clock": read().clock, "stamp": read().stamp}

        @app.tool
        def dynamic() -> dict:
            return {"stamp": read().stamp}

        reply = await app.call_tool("read")
        self.assertEqual(reply.structured_content["stamp"], "2024-01-01T12:00:00")
        self.assertEqual(reply.data.stamp, read().stamp)
        self.assertEqual(reply.data.clock, read().clock)
        self.assertEqual((await app.call_tool("instant")).data, instant())
        result = (await app.call_tool("schedule")).data
        self.assertEqual(result.stamp, read().stamp)
        self.assertEqual(result.clock, read().clock)
        self.assertTrue((await app.call_tool("dynamic", raise_on_error=False)).is_error)

    async def test_format_hints_leave_wire_values_unchanged(self):
        from hug import MCP

        app = MCP()
        payload = {
            "at": "01:02:03",
            "durations": ["P1DT2S", "-PT1S"],
            "data": "\x00été",
            "invalid": "not a duration",
        }
        duration = {"type": "string", "format": "duration"}

        @app.tool(
            output_schema={
                "type": "object",
                "properties": {
                    "at": {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/clock"}]},
                    "durations": {"type": "array", "items": duration},
                    "data": {"type": "string", "format": "binary"},
                    "invalid": duration,
                },
                "$defs": {"clock": {"type": "string", "format": "time"}},
            }
        )
        def read() -> MCP.Result:
            return MCP.Result(structured_content=payload)

        reply = await app.call_tool("read")
        self.assertEqual(reply.structured_content, payload)
        self.assertEqual(reply.data.at, time(1, 2, 3))
        self.assertEqual(
            reply.data.durations, [timedelta(days=1, seconds=2), timedelta(seconds=-1)]
        )
        self.assertEqual(reply.data.data, "\x00été".encode())
        self.assertEqual(reply.data.invalid, payload["invalid"])
        self.assertEqual(read().structured_content, payload)

    async def test_version_authority_and_concurrent_validation(self):
        from hug import MCP

        app = MCP()
        calls = []

        @app.tool(name="value", version="1.0")
        def old() -> int:
            calls.append(1)
            return 7

        @app.tool(
            name="value",
            version="2.0",
            output_schema={
                "type": "object",
                "properties": {"label": {"type": "string"}},
                "required": ["label"],
            },
        )
        def current(valid: bool = True) -> dict:
            calls.append(2)
            return {"label": "hello"} if valid else {}

        async with connect(app) as client:
            await client.list_tools()
            pinned, latest = await asyncio.gather(
                app.versions("1").call_tool("value"), client.call_tool("value")
            )
            self.assertEqual(pinned.data, 7)
            self.assertEqual(latest.data.label, "hello")
            with self.assertRaisesRegex(MCP.Error, "Invalid structured content"):
                await client.call_tool("value", {"valid": False})
        for version in (2.0, True, " "):
            with self.assertRaises(ValueError):
                app.versions(version)
        self.assertCountEqual(calls, [1, 2, 2])

    async def test_disconnected_and_invalid_requests(self):
        from hug import MCP, MCPClient

        app = MCP()
        with self.assertRaisesRegex(ValueError, "server URL"):
            connect(app, bearer="token")
        with self.assertRaisesRegex(ValueError, "Choose bearer"):
            MCPClient("https://example.invalid", bearer="token", http=object())
        client = connect(app)
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "Provided resource URI is invalid"):
                await client.read_resource("invalid_uri")
            with self.assertRaisesRegex(RuntimeError, "Connect"):
                await client.read_resource("data://valid")
            with self.assertRaisesRegex(RuntimeError, "Connect"):
                await client.call_tool("missing")
            async with client:
                self.assertTrue(await client.ping())

    async def test_prompt_scalars_and_unknown_values(self):
        from datetime import date, datetime
        from uuid import UUID

        from pydantic_core import PydanticSerializationError

        from hug import MCP

        app = MCP()
        calls = []

        class Unknown:
            def __repr__(self):
                raise AssertionError("must not describe private values")

            def model_dump(self):
                raise AssertionError("must not export arbitrary models")

        @app.prompt
        def echo(value: str) -> str:
            calls.append(value)
            return value

        async with connect(app) as client:
            for value in (Unknown(), {"nested": [Unknown()]}):
                with self.assertRaisesRegex(
                    PydanticSerializationError, "Unable to serialize"
                ):
                    await client.get_prompt("echo", {"value": value})
            with self.assertRaises(ValueError):
                await client.get_prompt("echo", {"value": [float("nan")]})
            self.assertEqual(calls, [])
            values = [
                date(2024, 1, 2),
                datetime(2024, 1, 2, 3, 4, 5),
                time(3, 4),
                timedelta(seconds=1),
                UUID(int=7),
            ]
            result = await client.get_prompt("echo", {"value": values})
            expected = '["2024-01-02","2024-01-02T03:04:05","03:04:00","PT1S","00000000-0000-0000-0000-000000000007"]'
            self.assertEqual(result.messages[0].content.text, expected)
            self.assertEqual(calls, [expected])

    async def test_roots_are_explicit_session_metadata(self):
        from mcp.types import Root

        from hug import MCP

        app = MCP()
        calls = []

        @app.tool
        async def listed() -> list[str]:
            # Ask the SDK peer exactly as a legacy server would.
            result = await app.with_context(lambda ctx: ctx.session.list_roots())
            return [str(item.uri) for item in result.roots]

        roots = [Root(uri="file:///public")]
        client = connect(app, roots=roots)
        roots[0].uri = "file:///changed"

        def current(context):
            calls.append(context.request_id)
            return ["file:///new"]

        async with client:
            self.assertEqual(
                (await client.call_tool("listed")).data, ["file:///public"]
            )
            self.assertEqual(calls, [])
        async with connect(app, roots=current) as dynamic:
            self.assertEqual((await dynamic.call_tool("listed")).data, ["file:///new"])
            self.assertEqual(len(calls), 1)
        async with connect(app, roots=[]) as empty:
            self.assertEqual((await empty.call_tool("listed")).data, [])
        with self.assertRaises(ValueError):
            connect(app, roots=["https://example.invalid"])
        with self.assertRaisesRegex(ValueError, "Choose roots"):
            connect(app, roots=[], list_roots_callback=current)

    async def test_roots_callback_failure_is_private(self):
        from mcp.types import ErrorData

        from hug import MCP

        calls = []

        async def failing(context):
            calls.append(context)
            raise ValueError("private path")

        client = connect(MCP(), roots=failing)
        failure = await client._list_roots(None)
        self.assertIsInstance(failure, ErrorData)
        self.assertEqual(failure.message, "Cannot list roots")
        self.assertNotIn("private", str(failure))
        self.assertEqual(calls, [None])

    async def test_array_hydration_requires_one_explicit_shape(self):
        from datetime import date

        from hug import MCP

        app = MCP()
        array = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"day": {"type": "string", "format": "date"}},
            },
        }
        fields = {
            "clear": {"anyOf": [{"type": "object"}, array]},
            "ambiguous": {"anyOf": [array, {"type": "array"}]},
            "open": {"anyOf": [array, {}]},
        }
        payload = {key: [{"day": "2026-12-31"}] for key in fields}

        @app.tool(output_schema={"type": "object", "properties": fields})
        def values() -> MCP.Result:
            return MCP.Result(structured_content=payload)

        reply = await app.call_tool("values")
        self.assertEqual(reply.data["clear"][0].day, date(2026, 12, 31))
        self.assertEqual(reply.data.ambiguous, payload["ambiguous"])
        self.assertEqual(reply.data.open, payload["open"])
        self.assertEqual(reply.structured_content, payload)

    async def test_prompt_records_only_send_declared_public_fields(self):
        from dataclasses import dataclass

        from pydantic_core import PydanticSerializationError

        from hug import MCP

        @dataclass
        class User:
            name: str
            age: int
            _private: str = "private"

        user = User("Alice", 30)
        user.undeclared = "secret"
        app = MCP()
        calls = []

        @app.prompt
        def echo(user: str) -> str:
            calls.append(user)
            return user

        async with connect(app) as client:
            result = await client.get_prompt("echo", {"user": [user]})
            self.assertEqual(
                result.messages[0].content.text, '[{"name":"Alice","age":30}]'
            )
            user.age = "secret"
            with self.assertRaisesRegex(
                PydanticSerializationError, "Unable to serialize"
            ):
                await client.get_prompt("echo", {"user": user})
        self.assertEqual(calls, ['[{"name":"Alice","age":30}]'])

    async def test_sampling_negotiation_and_live_handler(self):
        from mcp import types
        from mcp.shared.exceptions import McpError

        from hug import MCP

        app = MCP()
        calls = []

        @app.tool
        async def capabilities() -> str:
            async def inspect_peer(context):
                sampling = context.session.client_params.capabilities.sampling
                if sampling is None:
                    return "absent"
                return sampling.model_dump_json(exclude_none=True)

            return await app.with_context(inspect_peer)

        @app.tool
        async def complete() -> str:
            async def request(context):
                try:
                    reply = await context.session.create_message(
                        messages=[
                            types.SamplingMessage(
                                role="user",
                                content=types.TextContent(type="text", text="hello"),
                            )
                        ],
                        system_prompt="demo",
                        max_tokens=12,
                        related_request_id=context.request_id,
                    )
                except McpError as exc:
                    return exc.error.message
                return reply.content.text

            return await app.with_context(request)

        async def handler(messages, params, context):
            calls.append(
                (messages[0].content.text, params.systemPrompt, params.maxTokens)
            )
            return "local reply"

        def failure(messages, params, context):
            calls.append("failed")
            raise RuntimeError("private callback detail")

        async with connect(app) as client:
            self.assertEqual((await client.call_tool("capabilities")).data, "absent")
        for respond, expected in (
            (handler, "local reply"),
            (failure, "Sampling failed"),
            (lambda *_: "recovered", "recovered"),
        ):
            async with connect(app, sampling_handler=respond) as client:
                self.assertEqual((await client.call_tool("capabilities")).data, "{}")
                self.assertEqual((await client.call_tool("complete")).data, expected)
        self.assertEqual(calls, [("hello", "demo", 12), "failed"])

        caps = types.SamplingCapability(tools=types.SamplingToolsCapability())
        async with connect(
            app, sampling_handler=handler, sampling_capabilities=caps
        ) as explicit:
            self.assertEqual(
                (await explicit.call_tool("capabilities")).data, '{"tools":{}}'
            )
        with self.assertRaisesRegex(ValueError, "Choose sampling_handler"):
            connect(app, sampling_callback=handler, sampling_handler=handler)
        with self.assertRaises(TypeError):
            connect(app, sampling_handler="remote")

    async def test_sampling_rejects_undeclared_capabilities_and_unknown_results(self):
        from mcp import types

        from hug import MCP

        calls = []

        def handler(messages, params, context):
            calls.append(params.maxTokens)
            return object()

        client = connect(MCP(), sampling_handler=handler)
        for options in (
            {"includeContext": "allServers"},
            {"toolChoice": {"mode": "auto"}},
        ):
            params = types.CreateMessageRequestParams(
                messages=[], maxTokens=1, **options
            )
            error = await client._sample(None, params)
            self.assertEqual(error.code, types.INVALID_REQUEST)
        self.assertEqual(calls, [])
        plain = types.CreateMessageRequestParams(messages=[], maxTokens=2)
        self.assertEqual((await client._sample(None, plain)).message, "Sampling failed")
        self.assertEqual(calls, [2])

        reply = types.CreateMessageResult(
            role="assistant",
            model="fixture",
            content=types.TextContent(type="text", text="fixed"),
        )
        client = connect(MCP(), sampling_handler=lambda *_: reply)
        self.assertIs(await client._sample(None, plain), reply)

        async def cancel(*args):
            raise asyncio.CancelledError

        client = connect(MCP(), sampling_handler=cancel)
        with self.assertRaises(asyncio.CancelledError):
            await client._sample(None, plain)

    async def test_recursive_result_definitions_stay_at_the_wire_root(self):
        from pydantic import BaseModel

        from hug import MCP

        class Node(BaseModel):
            label: str
            children: list["Node"]

        calls = []

        def tree() -> Node:
            calls.append("tree")
            return Node(label="branch", children=[Node(label="leaf", children=[])])

        def trees() -> list[Node]:
            return [tree()]

        for inline in (True, False):
            calls.clear()
            app = MCP(dereference_schemas=inline)
            app.tool(tree)
            app.tool(trees)

            async with connect(app) as client:
                tools = await client.list_tools()
                self.assertEqual(calls, [])
                for tool in tools:
                    schema = tool.outputSchema
                    self.assertIn("$defs", schema)
                    self.assertNotIn("x-hug-definitions", str(schema))
                    self.assertNotIn("#/components/", str(schema))
                self.assertEqual(
                    (await client.call_tool("tree")).data.children[0].label, "leaf"
                )
                self.assertEqual(
                    (await client.call_tool("trees")).data[0].children[0].label, "leaf"
                )
            self.assertEqual(calls, ["tree", "tree"])
