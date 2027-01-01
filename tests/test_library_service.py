"""Exercise real local transports and separate, deliberately narrow grants."""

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


class LibraryService(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def cli(self, *args, status=2):
        result = subprocess.run(
            [HUG, *args],
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stdout if not status else result.stderr

    def test_review_is_not_a_grant(self):
        for command in ("mcp", "serve"):
            self.assertIn("--expose-library", self.cli(command, "statistics.mean"))
            self.assertIn(
                "data: list",
                self.cli(command, "statistics.mean", "--preview", status=0),
            )
            self.assertIn(
                "Browse only", self.cli(command, "os.system", "--expose-library")
            )
        (self.root / "statistics.py").write_text("raise AssertionError\n")
        self.assertIn("shadows", self.cli("mcp", "statistics.mean", "--expose-library"))

    def test_http(self):
        with server(
            self.root, "statistics.mean", api=True, api_options=["--expose-library"]
        ) as host:
            self.assertEqual(
                api_request(host, "/mean", '{"data":[10,20,30]}'), (200, b"20")
            )
            for invalid in (
                {},
                {"data": None},
                {"data": [1], "extra": 1},
                {"data": "[1]"},
                {"data": {"secret": 1}},
            ):
                code, body = api_request(host, "/mean", json.dumps(invalid))
                self.assertEqual(code, 400)
                self.assertNotIn(b"secret", body)
            self.assertIn(b"data must be a JSON array", body)
            self.assertEqual(
                api_request(host, "/mean", '{"data":[1],"data":[2]}')[0], 400
            )
            self.assertEqual(
                api_request(host, "/mean", json.dumps({"data": ["x" * 65536]}))[0], 413
            )
            self.assertEqual(api_request(host, "/median", "{}")[0], 404)
            self.assertEqual(
                api_request(
                    host, "/mean", '{"data":[1]}', Origin="https://foreign.test"
                )[0],
                403,
            )
            schema = json.loads(api_request(host, "/openapi.json")[1])
            self.assertEqual(set(schema["paths"]), {"/mean"})
            request = schema["paths"]["/mean"]["post"]["requestBody"]
            inputs = request["content"]["application/json"]["schema"]
            self.assertEqual(inputs["properties"]["data"], {"type": "array"})
            self.assertEqual(inputs["required"], ["data"])
            self.assertFalse(inputs["additionalProperties"])

    def assert_incomplete(self, detail):
        self.assertEqual(set(detail), {"code", "executed", "retryable", "error"})
        self.assertEqual(detail["code"], "incomplete_library_result")
        self.assertIs(detail["executed"], True)
        self.assertIs(detail["retryable"], False)
        for phrase in ("already ran", "Do not retry", "wrapper"):
            self.assertIn(phrase, detail["error"])
        self.assertNotIn("private", detail["error"])

    def test_incomplete_result_is_distinct_from_an_application_exception(self):
        for command in ("serve", "mcp"):
            preview = self.cli(command, "itertools.repeat", "--preview", status=0)
            self.assertIn("after the call has run", preview)
            self.assertIn("Do not retry", preview)
            self.assertIn("wrapper", preview)
        with server(
            self.root,
            "itertools.repeat",
            api=True,
            api_options=["--expose-library", "--overload", "2"],
        ) as host:
            code, body = api_request(host, "/repeat", '{"object":"private","times":51}')
            self.assertEqual(code, 500)
            self.assert_incomplete(json.loads(body))
        (self.root / "file.py").write_text(
            'def fail(): raise ValueError("incomplete_library_result private")\n'
        )
        with server(self.root, "file.py:fail", api=True) as host:
            self.assertEqual(api_request(host, "/fail", "{}"), (500, b""))

    @unittest.skipUnless(importlib.util.find_spec("attrs"), "needs attrs")
    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp-sdk]")
    def test_opaque_validator_has_the_same_error_over_http_and_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        target = "attrs.validators.ge"
        flags = ["--expose-library", "--trust-library"]
        with server(self.root, target, api=True, api_options=flags) as host:
            code, body = api_request(host, "/ge", '{"val":3}')
            self.assertEqual(code, 500)
            detail = json.loads(body)
            self.assert_incomplete(detail)
            self.assertNotIn("NumberValidator", detail["error"])

        async def exercise():
            params = StdioServerParameters(
                command=str(HUG),
                args=["mcp", target, *flags],
                cwd=self.root,
                env={"HUG_PYTHON": sys.executable},
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                reply = await client.call_tool("ge", {"val": 3})
                self.assertTrue(reply.isError)
                self.assertEqual(reply.structuredContent, detail)
                self.assertEqual(reply.content[0].text, detail["error"])

        asyncio.run(exercise())

    @unittest.skipUnless(importlib.util.find_spec("pint"), "needs pint")
    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp-sdk]")
    def test_quantity_refusal_and_correction(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        target = "pint.Quantity"
        flags = ["--expose-library", "--trust-library"]
        self.assertIn("--trust-library", self.cli("serve", target, "--expose-library"))
        with server(self.root, target, api=True, api_options=flags) as host:
            for payload in (
                {"value": "2 meter/second"},
                {"value": "2", "units": "meter/second"},
            ):
                code, body = api_request(host, "/Quantity", json.dumps(payload))
                self.assertEqual(code, 500)
                self.assert_incomplete(json.loads(body))
            self.assertEqual(
                api_request(host, "/Quantity", '{"value":"2 meter"}'),
                (200, b'"2 meter"'),
            )

        async def exercise():
            params = StdioServerParameters(
                command=str(HUG),
                args=["mcp", target, *flags],
                cwd=self.root,
                env={"HUG_PYTHON": sys.executable},
            )
            async with (
                asyncio.timeout(30),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                reply = await client.call_tool("Quantity", {"value": "2 meter/second"})
                self.assertTrue(reply.isError)
                self.assert_incomplete(reply.structuredContent)
                reply = await client.call_tool("Quantity", {"value": "2 meter"})
                self.assertFalse(reply.isError)
                self.assertEqual(reply.structuredContent["result"], "2 meter")

        asyncio.run(exercise())

    def test_ordinary_text_stays_text(self):
        (self.root / "file.py").write_text("def echo(data: str): return data\n")
        with server(self.root, "file.py:echo", api=True) as host:
            self.assertEqual(api_request(host, "/echo", '{"data":[1]}')[0], 400)
            self.assertEqual(
                api_request(host, "/echo", '{"data":"[1]"}'), (200, b'"[1]"')
            )

    def test_empty_diff_line_terminator(self):
        with server(
            self.root,
            "difflib.unified_diff",
            api=True,
            api_options=["--expose-library"],
        ) as host:
            for options, header in [({}, "--- \n"), ({"lineterm": ""}, "--- ")]:
                body = json.dumps({"a": ["a"], "b": ["b"], **options})
                status, result = api_request(host, "/unified-diff", body)
                self.assertEqual(status, 200, result)
                self.assertEqual(json.loads(result)[0], header)

    def test_variadic_operand(self):
        with server(
            self.root, "math.gcd", api=True, api_options=["--expose-library"]
        ) as host:
            for body, result in [
                ("{}", b"0"),
                ('{"integers":null}', b"0"),
                ('{"integers":[12,18]}', b"6"),
            ]:
                self.assertEqual(api_request(host, "/gcd", body), (200, result))
            self.assertEqual(api_request(host, "/gcd", '{"integers":12}')[0], 400)

    def test_objects_and_optional_operands(self):
        with server(
            self.root, "json.dumps", api=True, api_options=["--expose-library"]
        ) as host:
            value = {"items": [1, True, None]}
            for inputs, result in [
                ({"obj": value}, json.dumps(value)),
                ({"obj": value, "separators": None}, json.dumps(value)),
                (
                    {"obj": value, "separators": [",", ":"]},
                    json.dumps(value, separators=(",", ":")),
                ),
                ({"obj": "true"}, json.dumps("true")),
            ]:
                code, body = api_request(host, "/dumps", json.dumps(inputs))
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(body), result)
            for bad in [{"kwds": []}, {"separators": {}}, {"sort_keys": 1}]:
                self.assertEqual(
                    api_request(host, "/dumps", json.dumps({"obj": value, **bad}))[0],
                    400,
                )
            self.assertEqual(
                api_request(host, "/dumps", '{"obj":{"x":1,"x":2}}')[0], 400
            )
            schema = json.loads(api_request(host, "/openapi.json")[1])
            request = schema["paths"]["/dumps"]["post"]["requestBody"]
            inputs = request["content"]["application/json"]["schema"]
            self.assertEqual(inputs["required"], ["obj"])
            self.assertEqual(inputs["properties"]["kwds"]["type"], ["object", "null"])
            self.assertEqual(
                inputs["properties"]["separators"]["type"], ["array", "null"]
            )

    def test_method_grant_is_for_one_fresh_receiver_and_one_route(self):
        target = "datetime.date.isoformat"
        flags = ["--expose-library"]
        preview = self.cli("serve", target, "--preview", status=0)
        self.assertIn("new_year", preview)
        self.assertIn("new receiver", preview)
        with server(self.root, target, api=True, api_options=flags) as host:
            for year in (2020, 2024):
                values = {"new_year": year, "new_month": 2, "new_day": 29}
                self.assertEqual(
                    api_request(host, "/isoformat", json.dumps(values)),
                    (200, json.dumps(f"{year}-02-29").encode()),
                )
            self.assertEqual(api_request(host, "/isoformat", "{}")[0], 400)
            self.assertEqual(api_request(host, "/weekday", json.dumps(values))[0], 404)
        self.assertIn(
            "Browse only", self.cli("serve", "pathlib.Path.unlink", "--expose-library")
        )

    def test_explicit_constructor_has_no_persistent_receiver(self):
        with server(
            self.root, "datetime.date", api=True, api_options=["--expose-library"]
        ) as host:
            for year in (2020, 2024):
                self.assertEqual(
                    api_request(
                        host, "/date", json.dumps({"year": year, "month": 2, "day": 29})
                    ),
                    (200, json.dumps(f"{year}-02-29").encode()),
                )

    @unittest.skipUnless(
        importlib.util.find_spec("more_itertools"), "needs more_itertools"
    )
    def test_text_is_a_valid_iterable_operand(self):
        with server(
            self.root,
            "more_itertools.distinct_permutations",
            api=True,
            api_options=["--expose-library", "--trust-library"],
        ) as host:
            for iterable in ("aba", ["a", "b", "a"]):
                status, body = api_request(
                    host, "/distinct-permutations", json.dumps({"iterable": iterable})
                )
                self.assertEqual(status, 200, body)
                self.assertEqual(
                    sorted("".join(v) for v in json.loads(body)), ["aab", "aba", "baa"]
                )

    @unittest.skipUnless(importlib.util.find_spec("idna"), "needs idna")
    def test_external(self):
        self.assertIn(
            "--trust-library", self.cli("serve", "idna.encode", "--expose-library")
        )
        with server(
            self.root,
            "idna.encode",
            api=True,
            api_options=["--expose-library", "--trust-library"],
        ) as host:
            self.assertEqual(
                api_request(host, "/encode", '{"s":"example.org"}'),
                (200, b"\"b'example.org'\""),
            )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp-sdk]")
    def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise(target, tool, inputs, expected, flags):
            params = StdioServerParameters(
                command=str(HUG),
                args=["mcp", target, "--expose-library", *flags],
                cwd=self.root,
                env={"HUG_PYTHON": sys.executable},
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual([t.name for t in tools], [tool])
                schema = tools[0].inputSchema
                if tool == "mean":
                    self.assertEqual(schema["properties"]["data"], {"type": "array"})
                    self.assertEqual(schema["required"], ["data"])
                    bad = await client.call_tool(tool, {"data": {"secret": 1}})
                    self.assertTrue(bad.isError)
                    self.assertEqual(bad.content[0].text, "data must be a JSON array.")
                    oversized = await client.call_tool(tool, {"data": ["x" * 65536]})
                    self.assertTrue(oversized.isError)
                    self.assertIn("65536 characters", oversized.content[0].text)
                if tool == "urlencode":
                    self.assertEqual(
                        schema["properties"]["query"]["type"], ["array", "object"]
                    )
                    self.assertTrue(
                        (await client.call_tool(tool, {"query": True})).isError
                    )
                reply = await client.call_tool(tool, inputs)
                self.assertFalse(reply.isError, reply)
                self.assertEqual(reply.structuredContent, {"result": expected})
                self.assertTrue((await client.call_tool(tool, {})).isError)
                self.assertTrue((await client.call_tool("other", inputs)).isError)

        asyncio.run(
            exercise(
                "itertools.repeat",
                "repeat",
                {"object": "go", "times": 2},
                ["go", "go"],
                ["--overload", "2"],
            )
        )
        asyncio.run(
            exercise(
                "datetime.date.isoformat",
                "isoformat",
                {"new_year": 2024, "new_month": 2, "new_day": 29},
                "2024-02-29",
                [],
            )
        )
        asyncio.run(
            exercise(
                "difflib.unified_diff",
                "unified_diff",
                {"a": ["a"], "b": ["b"], "lineterm": ""},
                ["--- ", "+++ ", "@@ -1 +1 @@", "-a", "+b"],
                [],
            )
        )
        asyncio.run(exercise("statistics.mean", "mean", {"data": [10, 20, 30]}, 20, []))
        asyncio.run(
            exercise(
                "urllib.parse.urlencode",
                "urlencode",
                {"query": {"q": ["a", "b"]}, "doseq": True},
                "q=a&q=b",
                [],
            )
        )
        if importlib.util.find_spec("idna"):
            asyncio.run(
                exercise(
                    "idna.encode",
                    "encode",
                    {"s": "example.org"},
                    "b'example.org'",
                    ["--trust-library"],
                )
            )

    def test_select_one_overload_before_exposure(self):
        for command in ("serve", "mcp"):
            text = self.cli(
                command, "--overload", "2", "itertools.repeat", "--preview", status=0
            )
            self.assertIn("times: int", text)
            self.assertNotIn(
                "times:",
                self.cli(
                    command,
                    "itertools.repeat",
                    "--overload",
                    "1",
                    "--preview",
                    status=0,
                ),
            )
            for invalid in ("0", "3"):
                self.assertIn(
                    "listed overload",
                    self.cli(
                        command,
                        "itertools.repeat",
                        "--overload",
                        invalid,
                        "--expose-library",
                    ),
                )
        with server(
            self.root,
            "itertools.repeat",
            api=True,
            api_options=["--expose-library", "--overload", "2"],
        ) as host:
            self.assertEqual(
                api_request(host, "/repeat", '{"object":"go","times":2}')[0], 200
            )
            self.assertEqual(api_request(host, "/repeat", '{"object":"go"}')[0], 400)
            self.assertEqual(
                api_request(host, "/repeat", '{"object":"go","times":1,"variant":0}')[
                    0
                ],
                400,
            )

    def test_option_order(self):
        self.assertIn("number", self.cli("inspect", "--types", "math.sqrt", status=0))
        for command in ("mcp", "serve"):
            self.assertEqual(
                self.cli(command, "--preview", "statistics.mean", status=0),
                self.cli(command, "statistics.mean", "--preview", status=0),
            )
