"""Public OpenAPI tool schemas and calls using local mock transports."""

import importlib.util
import json
import unittest
from copy import deepcopy


def document(nested):
    prefix = "#/components/schemas/"
    union = {
        "oneOf": [{"$ref": prefix + name} for name in ("Circle", "Square")],
        "discriminator": {
            "propertyName": "kind",
            "mapping": {"circle": prefix + "Circle", "square": "Square"},
        },
    }
    schemas = {
        "Shape": union,
        "Circle": {
            "type": "object",
            "properties": {"radius": {"type": "number", "minimum": 0}},
            "required": ["radius"],
        },
        "Square": {
            "type": "object",
            "properties": {"width": {"type": "number"}, "kind": {"const": "square"}},
            "required": ["kind", "width"],
        },
    }
    ref = {"$ref": prefix + "Shape"}
    if nested:
        body = {
            "type": "object",
            "properties": {"first": ref, "rest": {"type": "array", "items": union}},
            "required": ["first"],
        }
    else:
        body = {**ref, "properties": {"owner": {"type": "string"}}}
    route = {
        "operationId": "draw",
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": body}},
        },
        "responses": {"200": {"description": "OK"}},
    }
    return {
        "openapi": "3.1.0",
        "components": {"schemas": schemas},
        "paths": {
            "/draw": {"post": route},
            "/other": {"get": {"operationId": "other"}},
        },
    }


@unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp]")
class TaggedRequests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import httpx

        self.sent = []
        self.status = 200

        def handle(request):
            self.sent.append(json.loads(request.content))
            return httpx.Response(self.status, json={"ok": True})

        self.http = httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(handle)
        )
        self.addAsyncCleanup(self.http.aclose)

    async def test_nested_variants(self):
        from hug import MCP

        spec = document(True)
        original = deepcopy(spec)
        app = MCP.from_openapi(spec, self.http, "draw")
        circle = {"kind": "circle", "radius": 2}
        square = {"kind": "square", "width": 3}
        async with app.client() as client:
            (tool,) = await client.list_tools()
            self.assertEqual(tool.name, "draw")
            fields = tool.inputSchema["properties"]
            for union in fields["first"], fields["rest"]["items"]:
                self.assertEqual(
                    [branch["required"] for branch in union["anyOf"]],
                    [["radius", "kind"], ["kind", "width"]],
                )
            for invalid in (
                {"radius": 2},
                {"kind": "circle"},
                {"kind": "circle", "radius": -1},
                {"kind": "other", "width": 3},
                {**circle, "width": 3},
            ):
                for args in ({"first": invalid}, {"first": circle, "rest": [invalid]}):
                    with self.assertRaises(MCP.Error):
                        await client.call_tool("draw", args)
            self.assertEqual(self.sent, [])
            args = {"first": circle, "rest": [square]}
            await client.call_tool("draw", args)
            self.assertEqual(self.sent, [args])
        self.assertEqual(spec, original)

    async def test_sibling_fields(self):
        from hug import MCP

        app = MCP.from_openapi(document(False), self.http, "draw")
        async with app.client() as client:
            (tool,) = await client.list_tools()
            self.assertEqual(
                set(tool.inputSchema["properties"]),
                {"owner", "kind", "radius", "width"},
            )
            self.assertEqual(self.sent, [])
            args = {"owner": "sam", "kind": "circle", "radius": 2}
            await client.call_tool("draw", args)
            self.assertEqual(self.sent, [args])

    async def test_invalid_mapping(self):
        from hug import MCP

        for target in ("Circle", "Missing", "https://local.invalid/Shape"):
            spec = document(False)
            union = spec["components"]["schemas"]["Shape"]
            union["discriminator"]["mapping"]["square"] = target
            with self.assertRaisesRegex(ValueError, "discriminator"):
                MCP.from_openapi(spec, self.http, "draw")
        self.assertEqual(self.sent, [])

    async def test_upstream_failure_is_not_replayed(self):
        from hug import MCP

        self.status = 503
        app = MCP.from_openapi(document(False), self.http, "draw")
        args = {"kind": "square", "width": 4}
        async with app.client() as client:
            with self.assertRaisesRegex(MCP.Error, "503"):
                await client.call_tool("draw", args)
        self.assertEqual(self.sent, [args])

    async def test_recursive_variant_is_rejected(self):
        from hug import MCP

        spec = document(True)
        shapes = spec["components"]["schemas"]
        shapes["Circle"]["properties"]["inner"] = {"$ref": "#/components/schemas/Shape"}
        with self.assertRaisesRegex(ValueError, "acyclic"):
            MCP.from_openapi(spec, self.http, "draw")
        self.assertEqual(self.sent, [])


@unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp]")
class SuccessSchemas(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import httpx

        self.requests = []
        self.payload = {"id": 1}

        def handle(request):
            self.requests.append(request)
            return httpx.Response(202, json=self.payload)

        self.http = httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(handle)
        )
        self.addAsyncCleanup(self.http.aclose)

    def app(self, primary, alternate, **fields):
        from hug import MCP

        def reply(shape):
            return {
                "description": "OK",
                "content": {"application/json": {"schema": shape}},
            }

        route = {
            "operationId": "submit",
            "responses": {"202": reply(alternate), "200": reply(primary)},
            **fields,
        }
        spec = {
            "openapi": "3.1.0",
            "paths": {"/items": {"post": route}},
            "components": {
                "schemas": {
                    "Item": {
                        "type": "object",
                        "properties": {"id": {"type": "integer"}},
                        "required": ["id"],
                    }
                }
            },
        }
        return MCP.from_openapi(spec, self.http, "submit")

    async def test_array_primary_wraps_alternate_under_one_result(self):
        ref = {"$ref": "#/components/schemas/Item"}
        app = self.app({"type": "array", "items": ref}, ref)
        async with app.client() as client:
            (tool,) = await client.list_tools()
            output = tool.outputSchema
            self.assertTrue(output["x-fastmcp-wrap-result"])
            array, item = output["properties"]["result"]["anyOf"]
            self.assertEqual(item["x-fastmcp-top-level-schema"], "Item")
            self.assertNotIn("x-fastmcp-top-level-schema", array["items"])
            self.assertEqual(self.requests, [])
            reply = await client.call_tool("submit", {})
            self.assertEqual(reply.structured_content, {"result": {"id": 1}})
            self.payload = {"id": "wrong"}
            with self.assertRaisesRegex(RuntimeError, "Invalid structured content"):
                await client.call_tool("submit", {})
            self.assertEqual(len(self.requests), 2)

    async def test_mixed_alternate_only_wraps_non_objects(self):
        from jsonschema import Draft202012Validator

        ref = {"$ref": "#/components/schemas/Item"}
        app = self.app(
            {"type": "object", "required": ["report"]},
            {"anyOf": [ref, {"type": "array", "items": ref}]},
        )
        async with app.client() as client:
            (tool,) = await client.list_tools()
            check = Draft202012Validator(tool.outputSchema)
            self.assertFalse(check.is_valid({"result": {"id": 1}}))
            self.assertFalse(check.is_valid({"result": [{"id": "bad"}]}))
            for value, expected in (
                ({"id": 1}, {"id": 1}),
                ([{"id": 2}], {"result": [{"id": 2}]}),
            ):
                self.payload = value
                reply = await client.call_tool("submit", {})
                self.assertEqual(reply.structured_content, expected)
            self.assertEqual(len(self.requests), 2)

    async def test_descriptions_and_collision_keep_locations_distinct(self):
        args = {
            "body": "contents",
            "body__query": "active",
            "filter": {"color": "blue"},
        }
        app = self.app(
            {"type": "object"},
            {"type": "object"},
            parameters=[
                {
                    "name": "body",
                    "in": "query",
                    "description": "Group",
                    "required": True,
                    "schema": {"type": "string"},
                },
                {
                    "name": "filter",
                    "in": "query",
                    "description": "Choose colors",
                    "style": "deepObject",
                    "schema": {
                        "type": "object",
                        "properties": {"color": {"type": "string"}},
                    },
                },
            ],
            requestBody={
                "required": True,
                "content": {"application/json": {"schema": {"type": "string"}}},
            },
        )
        async with app.client() as client:
            (tool,) = await client.list_tools()
            fields = tool.inputSchema["properties"]
            self.assertEqual(
                fields["body__query"]["description"], "Group (Query parameter)"
            )
            self.assertEqual(fields["filter"]["description"], "Choose colors")
            self.assertFalse(tool.inputSchema["additionalProperties"])
            for invalid in ({**args, "other": 1}, {**args, "filter": {"other": 1}}):
                bad = await client.call_tool("submit", invalid, raise_on_error=False)
                self.assertTrue(bad.is_error)
            self.assertEqual(self.requests, [])
            await client.call_tool("submit", args)
            (request,) = self.requests
            self.assertEqual(
                dict(request.url.params), {"body": "active", "filter[color]": "blue"}
            )
            self.assertEqual(json.loads(request.content), "contents")

    async def test_plain_text_is_utf8_and_requires_a_string(self):
        def body(shape, media="text/plain"):
            return {"required": True, "content": {media: {"schema": shape}}}

        obj = {"type": "object"}
        string = {"type": "string", "minLength": 1}
        for request in (body(obj), body(string, "text/plain; charset=latin1")):
            with self.assertRaisesRegex(ValueError, "UTF-8 string"):
                self.app(obj, obj, requestBody=request)
        app = self.app(obj, obj, requestBody=body(string))
        async with app.client() as client:
            for value in ("", 42):
                result = await client.call_tool(
                    "submit", {"body": value}, raise_on_error=False
                )
                self.assertTrue(result.is_error)
            self.assertFalse(self.requests)
            text = 'café "blue"'
            await client.call_tool("submit", {"body": text})
            (request,) = self.requests
            self.assertEqual(request.content, text.encode())
            self.assertEqual(request.headers["content-type"], "text/plain")

    async def test_tuple_members_resolve_before_dispatch(self):
        pair = {
            "type": "array",
            "prefixItems": [{"$ref": "#/components/schemas/Item"}, {"type": "integer"}],
            "minItems": 2,
            "maxItems": 2,
        }
        obj = {"type": "object"}
        app = self.app(
            obj,
            obj,
            requestBody={
                "required": True,
                "content": {"application/json": {"schema": pair}},
            },
        )
        async with app.client() as client:
            for value in ([{"id": "bad"}, 1], [{"id": 1}, "bad"], [{"id": 1}]):
                result = await client.call_tool(
                    "submit", {"body": value}, raise_on_error=False
                )
                self.assertTrue(result.is_error)
            self.assertFalse(self.requests)
            valid = [{"id": 1}, 2]
            await client.call_tool("submit", {"body": valid})
            self.assertEqual(json.loads(self.requests[0].content), valid)

    async def test_multipart_json_objects_and_empty_referenced_array(self):
        from email.parser import BytesParser
        from email.policy import default

        obj = {"type": "object"}
        media = {
            "schema": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {"$ref": "#/components/schemas/Item"},
                    },
                    "meta": obj,
                    "enabled": {"type": "boolean"},
                },
            },
            "encoding": {"items": {"contentType": "application/vnd.api+json"}},
        }
        app = self.app(
            obj,
            obj,
            requestBody={"required": True, "content": {"multipart/form-data": media}},
        )
        async with app.client() as client:
            invalid = await client.call_tool(
                "submit", {"items": [{"id": "wrong"}]}, raise_on_error=False
            )
            self.assertTrue(invalid.is_error)
            self.assertFalse(self.requests)
            for items in ([], [{"id": 1}, {"id": 2}]):
                await client.call_tool(
                    "submit", {"items": items, "meta": {"title": "é"}, "enabled": False}
                )
                request = self.requests[-1]
                header = (
                    f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
                )
                message = BytesParser(policy=default).parsebytes(
                    header + request.content
                )
                parts = list(message.iter_parts())
                self.assertEqual(
                    [part.get_content_type() for part in parts],
                    ["application/vnd.api+json"] * (len(items) or 1)
                    + ["application/json", "text/plain"],
                )
                self.assertEqual(
                    [json.loads(part.get_payload(decode=True)) for part in parts],
                    [*(items or [[]]), {"title": "é"}, False],
                )
            self.assertEqual(len(self.requests), 2)
