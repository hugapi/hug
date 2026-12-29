"""Installed-wheel contracts for optional Pydantic v2 support."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Annotated

import hug
from hug._projection import ProjectionError, compile_result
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

        @self.app.put("/orders/{number}", include=["items"], status=201)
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
            response = client.post(
                "/protected", json={"line": {"sku": "ab", "units": 2}}
            )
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

@hug.post("/save")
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

    def test_models_require_json_body(self):
        @self.app.get("/invalid")
        def invalid(order: Order):
            pass

        with self.assertRaisesRegex(ValueError, "JSON body"):
            hug.openapi(self.app)
