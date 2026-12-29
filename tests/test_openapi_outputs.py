"""Compare public response schemas with native projection and response framing."""

import json
import unittest
from dataclasses import dataclass
from enum import Enum
from typing import Literal

import hug
from hug import _snapshot


class Stage(Enum):
    DRAFT = "in progress"
    OPEN = DRAFT
    DONE = "complete"


@dataclass
class Line:
    stage: Stage
    _editor: str


@dataclass
class Report:
    batches: list[dict[str, tuple[Line, Literal["ok", "late"] | None]]]
    notes: tuple[Stage, ...]
    omitted: Literal["internal"]


class OpenAPIOutputs(unittest.TestCase):
    def test_nested_projection_and_choices(self):
        app = hug.Group()
        calls = []

        @app.get(
            "/report", include=["batches", "notes"], responses={404: dict[str, Stage]}
        )
        def report(found: bool = True) -> hug.Response[Report]:
            calls.append(found)
            if not found:
                return hug.Response({"last": Stage.DONE}, status=404)
            line = Line(Stage.OPEN, "private")
            return hug.Response(
                Report(
                    [{"a": (line, None), "_hidden": (line, "ok")}],
                    (Stage.DONE,),
                    "internal",
                )
            )

        with hug.TestClient(app) as client:
            doc = client.get("/openapi.json").json()
            self.assertEqual(calls, [])
            responses = doc["paths"]["/report"]["get"]["responses"]
            fields = responses["200"]["content"]["application/json"]["schema"][
                "properties"
            ]
            mapping = fields["batches"]["items"]
            self.assertEqual(mapping["propertyNames"], {"not": {"pattern": "^_"}})
            pair = mapping["additionalProperties"]
            self.assertEqual((pair["minItems"], pair["maxItems"]), (2, 2))
            line, flag = pair["prefixItems"]
            self.assertEqual(line["required"], ["stage"])
            stage = {"type": "string", "enum": ["in progress", "complete"]}
            self.assertEqual(line["properties"]["stage"], stage)
            self.assertEqual(
                flag["anyOf"],
                [{"type": "string", "enum": ["ok", "late"]}, {"type": "null"}],
            )
            self.assertEqual(fields["notes"], {"type": "array", "items": stage})
            missing = responses["404"]["content"]["application/json"]["schema"]
            self.assertEqual(missing["additionalProperties"], stage)
            for hidden in ("_editor", "omitted", "internal", "private", "DRAFT"):
                self.assertNotIn(hidden, json.dumps(doc))
            self.assertEqual(
                client.get("/report").json(),
                {
                    "batches": [{"a": [{"stage": "in progress"}, None]}],
                    "notes": ["complete"],
                },
            )
            self.assertEqual(
                client.get("/report?found=false").json(), {"last": "complete"}
            )

        self.assertEqual(_snapshot._shape(Report, None), (None, None, {}))
        self.assertEqual(_snapshot._shape(Stage, None), ("str", {}, {"type": "string"}))

    def test_examples_media_and_native_errors(self):
        app = hug.Group()
        calls = []

        @app.post("/select/{sku}", inputs={"mode": ("header", "X-Mode")})
        @hug.example(sku=7, mode="slow", count=0).returns("test-only")
        @hug.example(sku=8, mode="denied-case", count=1).raises(PermissionError)
        def select(sku: int, mode: str, count: int) -> str:
            calls.append((sku, mode, count))
            if mode == "denied-case":
                raise PermissionError
            return "test-only" if count == 0 else (count,)

        @app.get("/empty", responses={307: hug.Response[None]})
        def empty(move: bool = False) -> hug.Response[tuple[()]]:
            if move:
                return hug.redirect("/data")
            return hug.Response(())

        @app.get("/data")
        def data() -> hug.Response[bytes]:
            return hug.Response(b"data")

        with hug.TestClient(app) as client:
            doc = client.get("/openapi.json").json()
            op = doc["paths"]["/select/{sku}"]["post"]
            self.assertNotIn("test-only", json.dumps(doc))
            self.assertNotIn("denied-case", json.dumps(doc))
            params = {
                p["name"]: p["examples"]["case1"]["value"] for p in op["parameters"]
            }
            body = op["requestBody"]["content"]["application/json"]["examples"][
                "case1"
            ]["value"]
            self.assertEqual(calls, [])
            path = f"/select/{params['sku']}"
            headers = {"X-Mode": params["X-Mode"]}
            result = client.post(path, headers=headers, json=body)
            self.assertEqual(result.json(), "test-only")
            self.assertEqual(calls, [(7, "slow", 0)])
            media = result.headers.get_content_type()
            self.assertEqual(
                op["responses"]["200"]["content"][media]["schema"], {"type": "string"}
            )
            empty = doc["paths"]["/empty"]["get"]["responses"]
            self.assertNotIn("content", empty["307"])
            self.assertEqual(client.get("/empty?move=true").status_code, 307)
            self.assertEqual(client.get("/empty").json(), [])
            self.assertEqual(
                empty["200"]["content"][media]["schema"],
                {"type": "array", "minItems": 0, "maxItems": 0},
            )
            for code, reply in [
                (400, client.post(path, json=body)),
                (403, client.post(path, headers={"X-Mode": "denied-case"}, json=body)),
                (413, client.post(path, json={"count": "x" * 65536})),
                (415, client.post(path, content="{}")),
                (500, client.post(path, headers=headers, json={"count": 1})),
            ]:
                self.assertEqual(reply.status_code, code)
                self.assertIn(str(code), op["responses"])
            binary = doc["paths"]["/data"]["get"]["responses"]
            self.assertEqual(client.get("/data", content=b"x" * 65537).status_code, 413)
            self.assertIn("413", binary)
            media = client.get("/data").headers.get_content_type()
            self.assertEqual(
                binary["200"]["content"][media]["schema"]["format"], "binary"
            )
