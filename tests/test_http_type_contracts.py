"""Public HTTP planning, conversion, projection and diagnostics."""

import unittest
from dataclasses import dataclass
from typing import Annotated, Literal

import hug

try:
    import pydantic
except ModuleNotFoundError:
    pydantic = None


class Collections(unittest.TestCase):
    def test_aliases_and_whole_body_keep_order_and_types(self):
        app = hug.Group()
        seen = []

        @app.post(
            "/parts",
            inputs={
                "parts": ("body", ""),
                "colors": ("header", "X-Color"),
                "counts": ("query", "count"),
            },
        )
        def parts(parts: list[int], colors: list[str], counts: list[int]) -> list[int]:
            seen.append((parts, colors, counts))
            return parts + counts

        op = hug.openapi(app)["paths"]["/parts"]["post"]
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["type"], "array")
        self.assertEqual(schema["items"]["type"], "integer")
        params = {p["name"]: p for p in op["parameters"]}
        self.assertEqual(params["X-Color"]["style"], "simple")
        self.assertEqual(params["count"]["style"], "form")
        headers = [("X-Color", "red, green"), ("x-color", "yellow")]
        with hug.TestClient(app) as client:
            result = client.post("/parts?count=4&count=2", json=[9, 1], headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json(), [9, 1, 4, 2])
            for url, body in [
                ("/parts?count=1", [True]),
                ("/parts?count=X", [2]),
                ("/parts?count=1&counts=1", [1]),
                ("/parts?count=2", {"parts": [2]}),
            ]:
                self.assertEqual(
                    client.post(url, json=body, headers=headers).status_code, 400
                )
        self.assertEqual(seen, [([9, 1], ["red", "green", "yellow"], [4, 2])])

    def test_query_list_alias_and_duplicate_scalar(self):
        app = hug.Group()

        @app.get("/tags", inputs={"ids": ("query", "id"), "name": ("header", "X-Name")})
        def tags(ids: list[int], name: str) -> list[int]:
            return ids

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/tags?id=5", headers={"X-Name": "a"}).json(), [5]
            )
            self.assertEqual(
                client.get("/tags?id=5&id=3", headers={"X-Name": "a"}).json(), [5, 3]
            )
            duplicate = [("X-Name", "a"), ("X-Name", "b")]
            self.assertEqual(
                client.get("/tags?id=1", headers=duplicate).status_code, 400
            )


@unittest.skipUnless(
    pydantic
    and pydantic.VERSION.startswith("2.")
    and int(pydantic.VERSION.split(".")[1]) >= 12,
    "needs pydantic>=2.12,<3",
)
class ModelContracts(unittest.TestCase):
    def test_external_constraints_reach_every_boundary(self):
        app = hug.Group()
        seen = []

        @app.get("/quantity/{value}")
        def quantity(
            value: pydantic.PositiveInt,
            unit: Annotated[str, "display", pydantic.Field(min_length=2, max_length=4)],
        ) -> pydantic.PositiveInt:
            seen.append((value, unit))
            return value - 1

        op = hug.openapi(app)["paths"]["/quantity/{value}"]["get"]
        self.assertEqual(op["parameters"][0]["schema"]["exclusiveMinimum"], 0)
        self.assertEqual(op["parameters"][1]["schema"]["maxLength"], 4)
        result = op["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(result["exclusiveMinimum"], 0)
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/quantity/-1?unit=kg").status_code, 400)
            self.assertEqual(client.get("/quantity/2?unit=g").status_code, 400)
            self.assertEqual(client.get("/quantity/1?unit=kg").status_code, 500)
            self.assertEqual(client.get("/quantity/2?unit=kg").json(), 1)
        self.assertEqual(seen, [(1, "kg"), (2, "kg")])

    def test_unsupported_validation_metadata_fails_at_planning(self):
        app = hug.Group()

        @app.get("/invalid")
        def invalid(amount: Annotated[int, pydantic.Field(multiple_of=3)]):
            self.fail("planning executed the endpoint")

        with self.assertRaisesRegex(ValueError, "amount: unsupported .*MultipleOf"):
            hug.openapi(app)

    def test_field_aliases_on_plain_arguments_require_explicit_sources(self):
        app = hug.Group()

        @app.get("/amount")
        def amount(value: Annotated[int, pydantic.Field(alias="x", gt=0)]):
            self.fail("planning executed the endpoint")

        with self.assertRaisesRegex(ValueError, "value: Field aliases.*inputs="):
            hug.openapi(app)

    def test_alias_round_trip_and_explicit_response_projection(self):
        app = hug.Group()

        class Item(pydantic.BaseModel):
            item_id: pydantic.PositiveInt = pydantic.Field(alias="itemId")

        @dataclass
        class Stock:
            item_id: int
            cost: int

        @app.post("/echo", inputs={"item": ("body", "")})
        def echo(item: Item) -> Item:
            return item

        @app.get("/item", response_model=Item)
        def item() -> Stock:
            return Stock(2, 999)

        @app.get("/items", response_model=list[Item], include=["item_id"])
        def items() -> list[dict]:
            return [{"item_id": 1, "cost": 999}]

        @app.get("/bad", response_model=Item)
        def bad() -> Stock:
            return Stock(-2, 999)

        op = hug.openapi(app)["paths"]["/item"]["get"]
        schema = op["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["required"], ["itemId"])
        self.assertEqual(schema["properties"]["itemId"]["exclusiveMinimum"], 0)
        with hug.TestClient(app) as client:
            body = {"itemId": 2}
            self.assertEqual(client.get("/item").json(), body)
            self.assertEqual(client.get("/items").json(), [{"itemId": 1}])
            self.assertEqual(client.get("/bad").status_code, 500)
            first = client.post("/echo", json=body)
            self.assertEqual(client.post("/echo", json=first.json()).json(), body)

    def test_corrections_are_bounded_and_use_only_public_locations(self):
        app = hug.Group()

        class Line(pydantic.BaseModel):
            sku: str = pydantic.Field(min_length=2)
            units: pydantic.PositiveInt

        class Order(pydantic.BaseModel):
            lines: list[Line]

        @app.post("/order", inputs={"order": ("body", "")})
        def save(order: Order) -> int:
            self.fail("bad input reached handler")

        with hug.TestClient(app) as client:
            lines = [{"sku": "x", "units": 0}, {"sku": "y", "units": -1}]
            response = client.post("/order", json={"lines": lines})
            self.assertEqual(response.status_code, 400)
            issues = response.json()["errors"]
            self.assertEqual(
                [item["field"] for item in issues],
                [
                    "order.lines[0].sku",
                    "order.lines[0].units",
                    "order.lines[1].sku",
                    "order.lines[1].units",
                ],
            )
            self.assertEqual({item["code"] for item in issues}, {"model_constraint"})
            bad = [{"private-key": "internal-marker"}] * 90
            result = client.post("/order", json={"lines": bad})
            self.assertEqual(len(result.json()["errors"]), 64)
            self.assertNotIn("private-key", result.text)
            self.assertNotIn("internal-marker", result.text)

    def test_flat_query_model_uses_declared_names_defaults_and_validation(self):
        app = hug.Group()
        seen = []

        class Filters(pydantic.BaseModel):
            limit: pydantic.PositiveInt = pydantic.Field(
                alias="take", default=4, description="Maximum number of items"
            )
            tags: list[str] = pydantic.Field(default_factory=list)

        @app.get("/items")
        def items(filters: Filters) -> int:
            seen.append(filters)
            return filters.limit + len(filters.tags)

        @app.post("/items", inputs={"filters": ("query", "")})
        def add(filters: Filters, amount: int) -> int:
            return filters.limit + amount

        params = hug.openapi(app)["paths"]["/items"]["get"]["parameters"]
        self.assertEqual([p["name"] for p in params], ["take", "tags"])
        self.assertEqual(params[0]["schema"]["exclusiveMinimum"], 0)
        self.assertEqual(params[0]["schema"]["default"], 4)
        self.assertEqual(params[0]["description"], "Maximum number of items")
        self.assertNotIn("default", params[1]["schema"])
        self.assertFalse(params[0]["required"])
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/items").json(), 4)
            self.assertEqual(client.get("/items?take=2&tags=a&tags=b").json(), 4)
            self.assertEqual(
                client.post("/items?take=2", json={"amount": 9}).json(), 11
            )
            for query in ("take=0", "take=private-value", "take=4&take=3"):
                for denied in (
                    client.get("/items?" + query),
                    client.post("/items?" + query, json={"amount": 9}),
                ):
                    self.assertEqual(denied.status_code, 400)
                    self.assertEqual(denied.json()["errors"][0]["field"], "take")
                    self.assertNotIn("limit", denied.text)
                    self.assertNotIn("private-value", denied.text)
            for query in ["limit=4", "unknown=true"]:
                self.assertEqual(client.get("/items?" + query).status_code, 400)
        self.assertEqual(len(seen), 2)
        self.assertIsInstance(seen[0], Filters)
        self.assertEqual(seen[0].model_fields_set, set())
        self.assertEqual(seen[1].tags, ["a", "b"])

    def test_query_aliases_keep_factory_and_private_defaults_out_of_public_docs(self):
        calls = []

        def make_name():
            calls.append("factory")
            return "internal-marker"

        class Filters(pydantic.BaseModel):
            model_config = pydantic.ConfigDict(loc_by_alias=False)
            maximum: pydantic.PositiveInt = pydantic.Field(alias="filter-limit")
            sort: Literal["new", "old"] = "new"
            cached: bool = False
            note: str = "internal-marker"
            key: int = pydantic.Field(
                default=987654, alias="page", description="internal-marker"
            )
            cursor: str = pydantic.Field(default_factory=make_name)

        app = hug.Group()

        @app.get("/items")
        def items(filters: Filters) -> int:
            return filters.maximum

        document = hug.openapi(app)
        params = document["paths"]["/items"]["get"]["parameters"]
        defaults = {
            p["name"]: p["schema"]["default"]
            for p in params
            if "default" in p["schema"]
        }
        self.assertEqual(defaults, {"sort": "new", "cached": False})
        self.assertNotIn("internal-marker", str(document))
        self.assertNotIn("987654", str(document))
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/openapi.json").json(), document)
            self.assertEqual(calls, [])
            self.assertEqual(client.get("/items?filter-limit=4").json(), 4)
            self.assertEqual(calls, ["factory"])
            for suffix in ("", "?filter-limit=0", "?filter-limit=bad"):
                response = client.get("/items" + suffix)
                self.assertEqual(response.status_code, 400, response.text)
                self.assertEqual(response.json()["errors"][0]["field"], "filter-limit")
                self.assertNotIn("maximum", response.text)

    def test_query_alias_cannot_capture_another_argument(self):
        class Filters(pydantic.BaseModel):
            maximum: int = pydantic.Field(alias="take")

        app = hug.Group()

        @app.get("/items")
        def items(filters: Filters, take: int) -> int:
            self.fail("ambiguous operation executed")

        with self.assertRaisesRegex(ValueError, "distinct public query field"):
            hug.openapi(app)
