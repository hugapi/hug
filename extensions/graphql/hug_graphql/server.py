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


async def cancel(tasks):
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def connected(receive, work):
    async def disconnect():
        while (await receive())["type"] != "http.disconnect":
            pass

    operation = asyncio.create_task(work)
    listener = asyncio.create_task(disconnect())
    try:
        await asyncio.wait((operation, listener), return_when=asyncio.FIRST_COMPLETED)
        if operation.done():
            return operation.result()
    finally:
        await cancel((operation, listener))


async def execute(schema, doc, options, root=None):
    # A non-null field failure can finish graphql-core execution while
    # sibling resolver tasks are still using the request's providers.
    active = set()
    context = dict(options["context_value"], active=active)
    cache = {}
    token = _cache.set(cache)
    try:
        result = g.execute(
            schema, doc, root_value=root, **(options | {"context_value": context})
        )
        if inspect.isawaitable(result):
            result = await result
        return encode(output(result))
    finally:
        context["closed"] = True
        await cancel(tuple(active))
        await cancel([task for _, _, group in cache.values() for task in group])
        _cache.reset(token)


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def invalid_number(value):
    raise ValueError("Expected a finite JSON number")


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
        headers = {}
        accepts = set()
        for key, value in scope["headers"]:
            key = key.lower()
            if key in (b"authorization", b"content-type") and key in headers:
                return await fail(400)
            if key == b"accept":
                accepts.update(
                    item.split(b";")[0].strip().lower() for item in value.split(b",")
                )
            headers[key] = value
        if (
            headers.get(b"content-type", b"").split(b";")[0].strip().lower()
            != b"application/json"
        ):
            return await fail(415)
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
                data = json.loads(
                    raw, object_pairs_hook=unique, parse_constant=invalid_number
                )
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
                subscription = op.operation == g.OperationType.SUBSCRIPTION
                if subscription and b"text/event-stream" not in accepts:
                    return await fail(406)

                async def run():
                    async with protocol_request(
                        options["context_value"]["authorization"],
                        read_only=op.operation != g.OperationType.MUTATION,
                    ):
                        if not subscription:
                            return await execute(self.schema, doc, options)
                        stream = await g.create_source_event_stream(
                            self.schema, doc, **options
                        )
                        if isinstance(stream, g.ExecutionResult):
                            return await fail(400)
                        async with aclosing(stream):
                            await start(200, b"text/event-stream")
                            async for event in stream:
                                payload = await execute(
                                    self.schema, doc, options, event
                                )
                                await body(
                                    b"event: next\ndata: " + payload + b"\n\n", True
                                )
                    await body(b"event: complete\ndata: {}\n\n")

                payload = await connected(receive, run())
                if payload is not None:
                    await start(200)
                    await body(payload)
        except Exception as error:  # noqa: BLE001 - mask resolver and loader failures
            if not started:
                await fail(408 if isinstance(error, TimeoutError) else 400)
            elif subscription:
                with suppress(OSError):
                    await body(
                        b'event: next\ndata: {"errors":[{"message":"Stream closed"}]}\n\nevent: complete\ndata: {}\n\n'
                    )
