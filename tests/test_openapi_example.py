"""Request examples require deliberate selection on a standalone server."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from test_runtime import api_request, server

CODE = '''
from pathlib import Path
import hug

Path("imported").touch()

@hug.example(weight=10.5, international=True).named("Overseas").returns(987652)
@hug.example(weight=-1).named("Invalid").raises(ValueError)
@hug.example(weight=1).named("Quick")
def quote(weight: float, international: bool = False) -> float:
    """Quote.
    >>> quote(4)
    123492
    """
    with Path("calls").open("a") as log:
        print(weight, international, file=log)
    return weight * (4.5 if international else 1.25)
'''


class RequestExample(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "file.py"
        self.file.write_text(CODE)
        self.calls = self.root / "calls"
        self.imported = self.root / "imported"

    def serve(self, *args):
        return server(self.root, "quote", api=True, api_options=args)

    def test_standalone_nested_result_and_native_errors(self):
        self.file.write_text(
            "from typing import Literal\n"
            'def quote() -> dict[str, tuple[Literal["ok", "late"], int]]:\n'
            '    return {"shipping": ("ok", 4), "_secret": ("late", 5)}\n'
        )
        with self.serve() as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            op = json.loads(raw)["paths"]["/quote"]["post"]
            self.assertTrue({"403", "413", "500"}.issubset(op["responses"]))
            schema = op["responses"]["200"]["content"]["application/json"]["schema"]
            pair = schema["additionalProperties"]["prefixItems"]
            self.assertEqual(pair[0]["enum"], ["ok", "late"])
            self.assertEqual(pair[1]["type"], "integer")
            status, raw = api_request(host, "/quote", "{}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), {"shipping": ["ok", 4]})

    def test_quotes_submit_selected_request_without_publishing_the_price(self):
        root = shutil.copytree(
            Path(__file__).resolve().parents[1] / "examples/quotes",
            self.root / "quotes",
        )
        with server(
            root, "quote_shipping", api=True, api_options=("--example", "International")
        ) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            operation = json.loads(raw)["paths"]["/quote-shipping"]["post"]
            request = operation["requestBody"]["content"]["application/json"]
            self.assertEqual(request["example"], {"weight": 10, "international": True})
            response = operation["responses"]["200"]["content"]["application/json"]
            self.assertNotIn("example", response)
            self.assertNotIn(b"ValueError", raw)
            status, raw = api_request(
                host, "/quote-shipping", json.dumps(request["example"])
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), 45.0)

    def test_only_selected_request_is_in_schema_and_get_never_runs_handler(self):
        for selector, expected in [
            ((), None),
            (("--example", "Overseas"), {"weight": 10.5, "international": True}),
            (("--example", "Quick"), {"weight": 1}),
        ]:
            with self.subTest(selector=selector), self.serve(*selector) as host:
                status, raw = api_request(host, "/openapi.json")
                self.assertEqual(status, 200)
                for hidden in (
                    b"987652",
                    b"123492",
                    b"Overseas",
                    b'Invalid"',
                    b"Quick",
                ):
                    self.assertNotIn(hidden, raw)
                doc = json.loads(raw)
                self.assertEqual(list(doc["paths"]), ["/quote"])
                op = doc["paths"]["/quote"]["post"]
                self.assertEqual(op["description"], "Quote.")
                body = op["requestBody"]["content"]["application/json"]
                self.assertFalse(self.calls.exists())
                if expected is None:
                    self.assertNotIn("example", body)
                    continue
                self.assertEqual(body["example"], expected)
                self.assertNotIn(
                    "example", op["responses"]["200"]["content"]["application/json"]
                )
                status, result = api_request(
                    host, "/quote", json.dumps(body["example"])
                )
                self.assertEqual(status, 200)
                self.assertEqual(
                    json.loads(result), 47.25 if "international" in expected else 1.25
                )
                self.assertEqual(len(self.calls.read_text().splitlines()), 1)
                self.calls.unlink()

    def test_companion_id_and_omitted_defaults(self):
        case = {
            "id": "empty",
            "inputs": {"weight": 0},
            "expectation": {"kind": "returns", "value": 99999},
        }
        (self.root / "file.quote.examples.json").write_text(
            json.dumps({"version": 1, "cases": [case]})
        )
        with self.serve("--example", "empty") as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            self.assertNotIn(b"99999", raw)
            op = json.loads(raw)["paths"]["/quote"]["post"]
            self.assertEqual(
                op["requestBody"]["content"]["application/json"]["example"],
                {"weight": 0},
            )
            self.assertFalse(self.calls.exists())

    def test_refuse_unreviewed_and_registered_before_import(self):
        for opts in [
            ("--example",),
            ("--example", "Missing"),
            ("--example", "Invalid"),
            ("--example", "Quick", "--example", "Overseas"),
        ]:
            with self.assertRaises(RuntimeError), self.serve(*opts):
                self.fail("unexpected server")
        self.file.write_text(
            CODE.replace("def quote", '@hug.post("/orders")\ndef quote')
        )
        with self.assertRaises(RuntimeError), self.serve("--example", "Overseas"):
            self.fail("unexpected registered route")
        self.assertFalse(self.imported.exists())

    def test_changed_input_refuses_before_launch_and_invocation(self):
        self.file.write_text(CODE + '\nquote.__annotations__["weight"] = int\n')
        with (
            self.assertRaisesRegex(RuntimeError, "live JSON request"),
            self.serve("--example", "Overseas"),
        ):
            self.fail("unexpected server")
        self.assertTrue(self.imported.exists())
        self.assertFalse(self.calls.exists())

    def test_oversized_request_stops_before_import(self):
        self.file.write_text(
            "from pathlib import Path\nPath('imported').touch()\n"
            "def quote(a: str, b: str): pass\n"
        )
        case = {
            "id": "large",
            "inputs": {"a": "a" * 4096, "b": "b" * 4096},
            "expectation": {"kind": "input"},
        }
        (self.root / "file.quote.examples.json").write_text(
            json.dumps({"version": 1, "cases": [case]})
        )
        with (
            self.assertRaisesRegex(RuntimeError, "8 KiB"),
            self.serve("--example", "large"),
        ):
            self.fail("unexpected server")
        self.assertFalse(self.imported.exists())
