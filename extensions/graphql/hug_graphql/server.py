import asyncio
import inspect
import json
from contextlib import aclosing, suppress
from dataclasses import dataclass

import graphql as g
from graphql.validation import NoSchemaIntrospectionCustomRule

from hug.extensions import protocol_request

from . import _cache
from .client import revision


@dataclass(frozen=True)
class Limits:
    bytes: int = 65536
    depth: int = 12
    cost: int = 500
    aliases: int = 50
    seconds: float = 15


def check(document, op, limits):
    fragments = {
        d.name.value: d
        for d in document.definitions
        if isinstance(d, g.FragmentDefinitionNode)
    }
    cost = aliases = 0

    def walk(node, depth):
        nonlocal cost, aliases
        if depth > limits.depth:
            raise ValueError("Depth limit")
        for field in node.selection_set.selections:
            cost += 1
            aliases += bool(getattr(field, "alias", None))
            if cost > limits.cost or aliases > limits.aliases:
                raise ValueError("Query budget")
            if isinstance(field, g.FragmentSpreadNode):
                walk(fragments[field.name.value], depth + 1)
            elif field.selection_set:
                walk(field, depth + 1)

    walk(op, 1)


def output(result):
    data = {"data": result.data}
    if result.errors:
        data["errors"] = [
            {
                "message": "Forbidden"
                if isinstance(e.original_error, PermissionError)
                else "Operation failed",
                "path": e.path,
            }
            for e in result.errors
        ]
    return data


def encode(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":")).encode()


class Endpoint:
    def __init__(self, schema, *, limits=Limits(), ide=False, introspection=False):
        self.schema, self.limits, self.ide = schema, limits, ide
        self.version = revision(schema)
        self.rules = (
            g.specified_rules
            if introspection
            else (*g.specified_rules, NoSchemaIntrospectionCustomRule)
        )

    async def __call__(self, scope, receive, send):
        started = False

        async def start(status, content=b"application/json"):
            nonlocal started
            started = True
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [
                        (b"content-type", content),
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                    ],
                }
            )

        async def body(data=b"", more=False):
            await send({"type": "http.response.body", "body": data, "more_body": more})

        async def fail(status):
            await start(status)
            await body(encode({"errors": [{"message": "Request rejected"}]}))

        if scope["method"] == "GET" and self.ide and not scope.get("query_string"):
            from .ide import HTML

            await start(200, b"text/html; charset=utf-8")
            return await body(HTML.encode())
        if scope["method"] != "POST":
            return await fail(405)
        headers = dict(scope["headers"])
        if (
            headers.get(b"content-type", b"").split(b";")[0].lower()
            != b"application/json"
        ):
            return await fail(415)
        if sum(k == b"authorization" for k, v in scope["headers"]) > 1:
            return await fail(400)
        cache = {}
        token = _cache.set(cache)
        try:
            async with asyncio.timeout(self.limits.seconds):
                raw = bytearray()
                while True:
                    part = await receive()
                    if part["type"] == "http.disconnect":
                        return
                    raw.extend(part.get("body", b""))
                    if len(raw) > self.limits.bytes:
                        return await fail(413)
                    if not part.get("more_body"):
                        break
                data = json.loads(raw)
                if (
                    not isinstance(data, dict)
                    or not isinstance(data.get("query"), str)
                    or (
                        data.get("variables") is not None
                        and not isinstance(data["variables"], dict)
                    )
                    or (
                        data.get("operationName") is not None
                        and not isinstance(data["operationName"], str)
                    )
                ):
                    return await fail(400)
                version = data.get("extensions", {}).get("schema")
                if version is not None and version != self.version:
                    return await fail(409)
                doc = g.parse(data["query"], max_tokens=4096)
                op = g.get_operation_ast(doc, data.get("operationName"))
                if not op:
                    return await fail(400)
                check(doc, op, self.limits)
                if g.validate(self.schema, doc, rules=self.rules, max_errors=5):
                    return await fail(400)
                options = {
                    "context_value": {
                        "authorization": headers.get(b"authorization", b"").decode(
                            "ascii"
                        )
                        or None
                    },
                    "variable_values": data.get("variables"),
                    "operation_name": data.get("operationName"),
                }
                async with protocol_request(
                    options["context_value"]["authorization"],
                    read_only=op.operation != g.OperationType.MUTATION,
                ):
                    if op.operation == g.OperationType.SUBSCRIPTION:
                        if b"text/event-stream" not in headers.get(b"accept", b""):
                            return await fail(406)
                        stream = await g.create_source_event_stream(
                            self.schema, doc, **options
                        )
                        if isinstance(stream, g.ExecutionResult):
                            return await fail(400)
                        await start(200, b"text/event-stream")

                        async def pump():
                            async with aclosing(stream):
                                async for event in stream:
                                    result = g.execute(
                                        self.schema, doc, root_value=event, **options
                                    )
                                    if inspect.isawaitable(result):
                                        result = await result
                                    await body(
                                        b"event: next\ndata: "
                                        + encode(output(result))
                                        + b"\n\n",
                                        True,
                                    )
                                await body(b"event: complete\ndata: {}\n\n")

                        async def disconnect():
                            while (await receive())["type"] != "http.disconnect":
                                pass

                        tasks = [asyncio.create_task(f()) for f in (pump, disconnect)]
                        try:
                            done, _ = await asyncio.wait(
                                tasks, return_when=asyncio.FIRST_COMPLETED
                            )
                            for task in done:
                                task.result()
                        finally:
                            for task in tasks:
                                task.cancel()
                            await asyncio.gather(*tasks, return_exceptions=True)
                        return
                    result = g.execute(self.schema, doc, **options)
                    if inspect.isawaitable(result):
                        result = await result
                    payload = encode(output(result))
                    await start(200)
                    await body(payload)
        except Exception as error:  # noqa: BLE001 - mask resolver and loader failures
            if not started:
                await fail(408 if isinstance(error, TimeoutError) else 400)
            else:
                with suppress(OSError):
                    await body(
                        b'event: next\ndata: {"errors":[{"message":"Stream closed"}]}\n\nevent: complete\ndata: {}\n\n'
                    )
        finally:
            tasks = [task for _, _, group in cache.values() for task in group]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            _cache.reset(token)
