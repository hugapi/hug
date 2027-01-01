"""Installed-wheel contracts for optional Pydantic v2 support."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Annotated

from hug._projection import ProjectionError, compile_result

import hug
from test_runtime import api_request, server

try:
    import pydantic
except ModuleNotFoundError:
    pydantic = None

SUPPORTED = (
    pydantic
    and pydantic.VERSION.startswith("2.")
    and int(pydantic.VERSION.split(".")[1]) >= 12
)

if SUPPORTED:
    from pydantic import (
        BaseModel,
        Field,
        PrivateAttr,
        computed_field,
        field_validator,
        model_serializer,
    )

    class Line(BaseModel):
        sku: str = Field(min_length=2)
        units: int = Field(gt=0)

        @field_validator("sku")
        @classmethod
        def valid(cls, value):
            if value == "bad":
                raise ValueError("internal-marker")
            return value.upper()

    class Order(BaseModel):
        lines: list[Line] = Field(min_length=1)
        note: str | None = "internal-marker"

    class Summary(BaseModel):
        sku: str
        cost: int = Field(exclude=True)
        _private: str = PrivateAttr(default="internal-marker")

        @computed_field
        @property
        def computed(self) -> str:
            raise AssertionError("never read a computed field")

        @model_serializer
        def dump(self):
            raise AssertionError("never call the serializer")

    class WarehouseSummary(Summary):
        supplier: str

    class Receipt(BaseModel):
        items: list[Summary]
        clerk: str

    class InternalReceipt(Receipt):
        audit: str


class OptionalImport(unittest.TestCase):
    def test_plain_application_does_not_import_pydantic(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """
import sys
import hug
app = hug.Group()
@app.post("/stock")
def stock(units: int) -> int:
    return units
hug.openapi(app)
with hug.TestClient(app) as client:
    assert client.post("/stock", json={"units": 4}).json() == 4
assert "pydantic" not in sys.modules
""",
            ],
            check=True,
            timeout=10,
        )


@unittest.skipUnless(SUPPORTED, "needs pydantic>=2.12,<3")
class PydanticModels(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.app = hug.Group()

        @self.app.put(
            "/orders/{number}",
            inputs={"order": "embedded"},
            include=["items"],
            status=201,
        )
        def save(number: int, order: Order) -> hug.Response[Receipt]:
            self.calls.append((number, order))
            items = [
                WarehouseSummary(sku=line.sku, cost=100, supplier="internal-marker")
                for line in order.lines
            ]
            return hug.Response(
                InternalReceipt(
                    items=items, clerk="internal-marker", audit="internal-marker"
                ),
                status=201,
            )

    def test_nested_validation_projection_and_schema(self):
        document = hug.openapi(self.app)
        operation = document["paths"]["/orders/{number}"]["put"]
        schema = operation["requestBody"]["content"]["application/json"]["schema"]
        order = schema["properties"]["order"]
        self.assertEqual(order["required"], ["lines"])
        lines = order["properties"]["lines"]
        self.assertEqual(lines["minItems"], 1)
        self.assertFalse(lines["items"]["additionalProperties"])
        self.assertEqual(lines["items"]["properties"]["units"]["exclusiveMinimum"], 0)
        result = operation["responses"]["201"]["content"]["application/json"]["schema"]
        self.assertEqual(result["required"], ["items"])
        self.assertEqual(result["properties"]["items"]["items"]["required"], ["sku"])
        for marker in (
            "internal-marker",
            "_private",
            "cost",
            "supplier",
            "computed",
            "clerk",
            "audit",
            "$ref",
        ):
            self.assertNotIn(marker, json.dumps(document))
        with hug.TestClient(self.app) as client:
            self.assertEqual(client.get("/openapi.json").json(), document)
            self.assertEqual(self.calls, [])
            response = client.put(
                "/orders/4", json={"order": {"lines": [{"sku": "ab", "units": 5}]}}
            )
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json(), {"items": [{"sku": "AB"}]})
        number, order = self.calls[0]
        self.assertEqual(number, 4)
        self.assertIsInstance(order, Order)
        self.assertIsInstance(order.lines[0], Line)
        self.assertEqual(order.model_fields_set, {"lines"})

    def test_rejects_invalid_and_private_values_before_handler(self):
        with hug.TestClient(self.app) as client:
            for line, location in [
                ({"sku": "ab", "units": 0}, "order.lines[0].units"),
                ({"sku": "bad", "units": 1}, "order.lines[0].sku"),
                (
                    {"sku": "ab", "units": 2, "_private": "internal-marker"},
                    "order.lines[0]",
                ),
                ({"sku": "ab"}, "order.lines[0].units"),
            ]:
                response = client.put("/orders/4", json={"order": {"lines": [line]}})
                self.assertEqual(response.status_code, 400, response.text)
                self.assertIn(location, response.text)
                self.assertNotIn("_private", response.text)
                self.assertNotIn("internal-marker", response.text)
            for value in (None, "{}", [], {}):
                self.assertEqual(
                    client.put("/orders/4", json={"order": value}).status_code, 400
                )
            duplicate = client.put(
                "/orders/4",
                content='{"order":{"lines":[],"lines":[]}}',
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(self.calls, [])

    def test_nullable_lists_and_provider_denial(self):
        @self.app.patch("/rows")
        async def rows(lines: list[Line] | None = None) -> list[Line]:
            return lines or []

        def deny(request):
            raise PermissionError("internal-marker")

        @self.app.post(
            "/protected-raw", provide={"_actor": deny}, inputs={"line": ("body", "")}
        )
        @self.app.post("/protected", provide={"_actor": deny})
        def protected(line: Line, *, _actor) -> str:
            self.calls.append(line)
            return "unexpected"

        with hug.TestClient(self.app) as client:
            for data in ({}, {"lines": None}):
                self.assertEqual(client.patch("/rows", json=data).json(), [])
            response = client.patch(
                "/rows", json={"lines": [{"sku": "ab", "units": 2}]}
            )
            self.assertEqual(response.json(), [{"sku": "AB", "units": 2}])
            line = {"sku": "ab", "units": 2}
            for path, data in (
                ("/protected", {"line": line}),
                ("/protected-raw", line),
            ):
                response = client.post(path, json=data)
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("internal-marker", response.text)
        self.assertEqual(self.calls, [])

    def test_projection_rejects_invalid_results_and_hidden_selections(self):
        for name in ("_private", "cost", "computed", "supplier"):
            with self.assertRaises(ProjectionError):
                compile_result(Summary, [name])
        with self.assertRaises(ProjectionError):
            compile_result(Summary)(Summary.model_construct(sku=4, cost=10))

        @self.app.get("/wrong")
        def wrong() -> Summary:
            return {"sku": "internal-marker"}

        with hug.TestClient(self.app) as client:
            response = client.get("/wrong")
            self.assertEqual(response.status_code, 500)
            self.assertNotIn("internal-marker", response.text)

    def test_hug_output_guarantee_and_conditional_exclusion(self):
        class Count(BaseModel):
            units: Annotated[int, hug.Range(ge=1)]
            internal: str = Field(exclude_if=lambda value: False)

        project = compile_result(Count)
        self.assertEqual(project(Count(units=2, internal="hidden")), {"units": 2})
        with self.assertRaises(ProjectionError):
            project(Count(units=0, internal="hidden"))

    def test_socket_model_request_and_projected_result(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text("""
from __future__ import annotations
import hug
from pydantic import BaseModel, Field

class Line(BaseModel):
    stock: int = Field(ge=1)
    _owner: str = "private"

class Stock(BaseModel):
    line: Line

@hug.post("/raw", inputs={"stock": ("body", "")})
@hug.post("/save", inputs={"stock":"embedded"})
def save(stock: Stock) -> Stock:
    return stock
""")
            with server(root, "app.py", dev=True) as host:
                status, data = api_request(
                    host, "/save", '{"stock":{"line":{"stock":5}}}'
                )
                self.assertEqual(status, 200, data)
                self.assertEqual(json.loads(data), {"line": {"stock": 5}})
                status, data = api_request(
                    host, "/save", '{"stock":{"line":{"stock":0}}}'
                )
                self.assertEqual(status, 400, data)
                self.assertIn(b"stock.line.stock", data)
                status, data = api_request(host, "/raw", '{"line":{"stock":5}}')
                self.assertEqual(status, 200, data)
                self.assertEqual(json.loads(data), {"line": {"stock": 5}})
                status, data = api_request(
                    host, "/raw", '{"line":{"stock":4,"stock":5}}'
                )
                self.assertEqual(status, 400, data)

    def test_whole_body_uses_same_model_and_projection_as_named_body(self):
        @self.app.put(
            "/raw/{number}",
            inputs={
                "order": ("body", ""),
                "audit": ("query", "log"),
                "trace": ("header", "X-Trace"),
                "branch": ("cookie", "office"),
            },
            include=["items"],
            status=201,
        )
        def save(
            number: int, order: Order, audit: bool, trace: str, branch: str
        ) -> hug.Response[Receipt]:
            self.calls.append((number, order, audit, trace, branch))
            return hug.Response(
                InternalReceipt(
                    items=[
                        WarehouseSummary(
                            sku=order.lines[0].sku, cost=1, supplier="hidden"
                        )
                    ],
                    clerk="hidden",
                    audit="hidden",
                ),
                status=201,
            )

        document = hug.openapi(self.app)
        op = document["paths"]["/raw/{number}"]["put"]
        named = document["paths"]["/orders/{number}"]["put"]
        self.assertEqual(
            op["requestBody"]["content"]["application/json"]["schema"],
            named["requestBody"]["content"]["application/json"]["schema"]["properties"][
                "order"
            ],
        )
        self.assertEqual(op["responses"]["201"], named["responses"]["201"])
        self.assertEqual(
            [(p["in"], p["name"]) for p in op["parameters"]],
            [
                ("path", "number"),
                ("query", "log"),
                ("header", "X-Trace"),
                ("cookie", "office"),
            ],
        )
        order = {"lines": [{"sku": "az", "units": 2}]}
        options = {"headers": {"X-Trace": "a"}, "cookies": {"office": "west"}}
        path = "/raw/7?log=true"
        with hug.TestClient(self.app) as client:
            self.assertEqual(client.get("/openapi.json").json(), document)
            self.assertEqual(self.calls, [])
            result = client.put(path, json=order, **options)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json(), {"items": [{"sku": "AZ"}]})
            self.assertEqual(self.calls, [(7, Order(**order), True, "a", "west")])
            self.calls.clear()
            self.assertEqual(client.put("/orders/7", json=order).status_code, 400)
            for extra in ("&order=other", "&log=false", "&number=7"):
                response = client.put(path + extra, json=order, **options)
                self.assertEqual(response.status_code, 400)
                self.assertIn("duplicate_source", response.text)
            for invalid in ({"order": order}, dict(order, trace="other"), [], None, {}):
                self.assertEqual(
                    client.put(path, json=invalid, **options).status_code, 400
                )
            bad = client.put(
                path, json={"lines": [{"sku": "bad", "units": 1}]}, **options
            )
            self.assertEqual(bad.status_code, 400)
            self.assertIn("order.lines[0].sku", bad.text)
            self.assertNotIn("internal-marker", bad.text)
        self.assertEqual(self.calls, [])

    def test_whole_body_nullable_list_and_duplicate_keys(self):
        @self.app.patch("/rows", inputs={"lines": ("body", "")})
        @hug.example(lines=None)
        def rows(lines: list[Line] | None = None) -> list[Line]:
            self.calls.append(lines)
            return lines or []

        body = hug.openapi(self.app)["paths"]["/rows"]["patch"]["requestBody"]
        self.assertFalse(body["required"])
        media = body["content"]["application/json"]
        self.assertEqual(media["schema"]["type"], ["array", "null"])
        self.assertEqual(media["schema"]["items"]["required"], ["sku", "units"])
        self.assertEqual(media["examples"]["case1"], {"value": None})
        with hug.TestClient(self.app) as client:
            self.assertEqual(client.patch("/rows").json(), [])
            self.assertEqual(client.patch("/rows", json=None).json(), [])
            response = client.patch("/rows", json=[{"sku": "az", "units": 2}])
            self.assertEqual(response.json(), [{"sku": "AZ", "units": 2}])
            self.assertEqual(self.calls, [None, None, [Line(sku="AZ", units=2)]])
            self.calls.clear()
            for data in (
                "{}",
                '[{"sku":"az","units":1,"units":2}]',
                '[{"sku":"az","units":2,"a.b":3}]',
            ):
                response = client.patch(
                    "/rows", content=data, headers={"Content-Type": "application/json"}
                )
                self.assertEqual(response.status_code, 400, response.text)
            self.assertEqual(client.patch("/rows", content="[]").status_code, 415)
        self.assertEqual(self.calls, [])

    def test_whole_body_rejects_ambiguous_routes_before_serving(self):
        def two(order: Order, other: Line) -> int:
            return 1

        def extra(order: Order, dry: bool = False) -> int:
            return 2

        def scalar(order: int) -> int:
            return 3

        for fn, names in (
            (two, ["order", "other"]),
            (extra, ["order"]),
            (scalar, ["order"]),
        ):
            app = hug.Group()
            app.post("/invalid", inputs={k: ("body", "") for k in names})(fn)
            with self.assertRaisesRegex(ValueError, "whole JSON body"):
                hug.openapi(app)
        with self.assertRaisesRegex(ValueError, "body"):
            hug.Group().post("/invalid", inputs={"order": ("body", "nested")})(two)

    def test_models_require_json_body(self):
        @self.app.get("/invalid")
        def invalid(order: Order):
            pass

        with self.assertRaisesRegex(ValueError, "JSON body"):
            hug.openapi(self.app)
