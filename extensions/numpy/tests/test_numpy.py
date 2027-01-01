"""Run outside the checkout against installed wheels."""

import asyncio
import io
import json
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import numpy as np
from hug_numpy import install, numpy_output
from jsonschema import Draft202012Validator

import hug

STATION = Path(__file__).resolve().parents[1] / "examples/station.py"
station = runpy.run_path(str(STATION))
measurements = station["measurements"]
Readings = station["Readings"]
EXPECTED = {
    "station": "north",
    "celsius": [[19.5, 20.0, 20.5], [21.0, 21.5, 22.0]],
    "mean": 20.75,
    "calibrated": True,
}


def dynamic():
    raise AssertionError("Presentation must not invoke the handler")


class Provider(unittest.TestCase):
    def setUp(self):
        self.group = hug.Group()
        install(self.group)

    def show(self, value, to="json"):
        return hug.present(dynamic, value, group=self.group, to=to)

    def test_shapes_and_scalars(self):
        for value in (
            np.array(7),
            np.empty((2, 0)),
            np.empty((0, 3)),
            np.arange(24).reshape(2, 3, 4)[:, ::-1],
            np.array(["雪"]),
            np.array([True]),
            np.int8(-1),
            np.uint64(2**53 - 1),
            np.longlong(1),
            np.float16(0.1),
            np.float32(0.1),
            np.float64(1.0000000000000002),
            np.bool_(False),
            np.str_("雪"),
        ):
            with self.subTest(dtype=value.dtype):
                expected = value.tolist()
                actual = self.show({"samples": [value]}, "custom")["samples"][0]
                self.assertIs(type(actual), type(expected))
                self.assertEqual(actual, expected)
                self.assertEqual(
                    json.loads(json.dumps(actual, allow_nan=False)), expected
                )

    def test_limits(self):
        self.assertEqual(len(self.show(np.arange(10_000))), 10_000)
        for value in (
            np.array([np.inf]),
            np.float32(-np.inf),
            np.float64(np.nan),
            np.uint64(2**64 - 1),
            np.array([-(2**53)]),
            np.arange(10_001),
            np.empty((10_001, 0)),
            np.zeros((1, 1, 1, 1)),
            np.empty(1, dtype="U262145"),
            np.array([1j]),
            np.array([b"x"]),
            np.array(["2001"], dtype="datetime64[Y]"),
            np.zeros(1, dtype=[("x", "i4")]),
            np.ma.array([1], mask=True),
        ):
            for target in ("json", "text"):
                with (
                    self.subTest(dtype=value.dtype, target=target),
                    self.assertRaises(hug.GuaranteeError),
                ):
                    self.show(value, target)

    def test_numeric_base_cannot_hide_structured_fields(self):
        touched = []

        class Title:
            def __repr__(self):
                touched.append(True)
                return "secret"

        fields = [("public", "u2"), ((Title(), "_private"), "u2")]
        array = np.zeros(1, dtype=np.dtype((np.uint32, fields)))
        array["_private"] = 123
        for target in ("json", "text"):
            with self.subTest(target=target), self.assertRaises(hug.GuaranteeError):
                self.show(array, target)
        self.assertFalse(touched)

    def test_no_object_traversal(self):
        touched = []

        class Secret:
            def __repr__(self):
                touched.append(True)
                return "secret"

        array = np.empty(1, dtype=object)
        array[0] = Secret()
        for target in ("text", "json"):
            with self.assertRaises(hug.GuaranteeError) as caught:
                self.show(array, target)
            self.assertNotIn("secret", str(caught.exception))
        self.assertFalse(touched)

    def test_missing_dependency(self):
        with (
            patch.dict(sys.modules, numpy=None),
            self.assertRaisesRegex(ImportError, "Install hug-numpy"),
        ):
            install(hug.Group())

    def test_group_scope_and_schema(self):
        second = hug.Group()
        with self.assertRaises(TypeError):
            hug.present(measurements, measurements(), group=second)
        install(second)

        @second.format(np.ndarray, to="json", opaque=True)
        def shape(value) -> list[int]:
            return list(value.shape)

        for group, samples in ((second, [2, 3]), (self.group, EXPECTED["celsius"])):
            group.get("/samples")(measurements)
            response = group.openapi()["paths"]["/samples"]["get"]["responses"]["200"]
            schema = response["content"]["application/json"]["schema"]
            self.assertEqual(set(schema["properties"]), set(EXPECTED))
            self.assertEqual(schema["properties"]["mean"]["type"], "number")
            with hug.TestClient(group) as client:
                data = client.get("/samples").json()
                self.assertEqual(data, EXPECTED | {"celsius": samples})
                validator = Draft202012Validator(schema)
                validator.validate(data)
                self.assertFalse(validator.is_valid(data | {"celsius": {"x": 1}}))
        self.assertIs(type(measurements().celsius), np.ndarray)

    def test_command(self):
        def run(command):
            return subprocess.check_output(
                [sys.executable, "-I", STATION, command], text=True
            )

        self.assertEqual(json.loads(run("export")), EXPECTED)
        text = run("show")
        self.assertIn("2×3 float64", text)
        self.assertNotIn("GH-17", text)

    def test_tool_and_views(self):
        calls = []

        def sample() -> Readings:
            calls.append(1)
            return measurements()

        self.assertIs(numpy_output()(sample), sample)
        app = hug.MCP("greenhouse")
        app.tool()(sample)

        async def run():
            async with hug.MCPClient(app) as client:
                (tool,) = await client.list_tools()
                self.assertFalse(calls)
                reply = await client.call_tool("sample", {})
                self.assertEqual(calls, [1])
                self.assertEqual(reply.structured_content, EXPECTED)
                Draft202012Validator(tool.outputSchema).validate(
                    reply.structured_content
                )
                self.assertIn("2×3 float64", str(reply.content))
                self.assertNotIn("GH-17", str(reply))

        asyncio.run(run())
        value = sample()
        for interface in ("web", "desktop", "tui"):
            view = hug.present(sample, value, to="ui", interface=interface)
            self.assertIn("2×3 float64", view["celsius"])
        self.assertIs(type(value.mean), np.float64)

    def test_denial_and_conversion_failure(self):
        calls = []

        @self.group.post("/blocked", requires=lambda: False)
        def blocked() -> np.ndarray:
            calls.append("blocked")
            return np.array([1])

        @self.group.post("/log")
        def log() -> np.ndarray:
            calls.append("logged")
            return np.array(["private"], dtype=object)

        with redirect_stderr(io.StringIO()), hug.TestClient(self.group) as client:
            self.assertEqual(client.post("/blocked").status_code, 403)
            response = client.post("/log")
            self.assertEqual(response.status_code, 500)
            self.assertNotIn(b"private", response.content)
        self.assertEqual(calls, ["logged"])

    def test_array_schema(self):
        @self.group.get("/samples")
        def samples() -> np.ndarray:
            raise AssertionError("Schemas must not sample the handler")

        response = self.group.openapi()["paths"]["/samples"]["get"]["responses"]["200"]
        schema = response["content"]["application/json"]["schema"]
        validator = Draft202012Validator(schema)
        for value in (np.array(1), np.array([]), np.empty((2, 0)), np.ones((1, 2, 3))):
            validator.validate(hug.present(samples, value, group=self.group))
        for invalid in (None, {}, [None], [[[[1]]]]):
            self.assertFalse(validator.is_valid(invalid))
