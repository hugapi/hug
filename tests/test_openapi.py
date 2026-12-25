"""Compare derived OpenAPI operations against the installed HTTP adapter."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

APP = """
from dataclasses import dataclass
from pathlib import Path
import hug

print("import-marker")

@dataclass
class Address:
    city: str
    _code: str

@dataclass
class User:
    address: Address
    email: str | None
    _age: int

@dataclass
class AddressInput:
    city: str

def identify(request):
    Path("called").touch()
    return "reader"

@hug.get("/users", include=["address"], provide={"_actor": identify})
@hug.post("/users", provide={"_actor": identify}, timeout_ms=5000)
def users(address: AddressInput, tag: list[str], key: int = 987654, *, _actor) -> list[User]:
    Path("called").touch()
    return [User(Address(address.city, "hidden"), None, 99)]

@hug.page("/")
def home():
    Path("called").touch()
    return "Hello"

@hug.get("/dynamic")
def dynamic() -> dict:
    return {}
"""


def response(operation):
    return operation["responses"]["200"]["content"]["application/json"]["schema"]


class OpenAPI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = self.root / "app.py"
        self.script.write_text(APP)

    def export(self, *args, status=0):
        result = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", "--openapi", *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "called").exists())
        for marker in [
            "import-marker",
            "_actor",
            "_code",
            "_age",
            "987654",
            "private-marker",
        ]:
            self.assertNotIn(marker, result.stdout + result.stderr)
        if status:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
            return
        return json.loads(result.stdout)["paths"]

    def test_selection_and_actual_bytes(self):
        paths = self.export()
        self.assertEqual(set(paths), {"/users", "/dynamic"})
        self.assertEqual(response(paths["/dynamic"]["get"]), {})
        operations = paths["/users"]
        self.assertEqual(self.export("users"), {"/users": operations})
        get, post = operations["get"], operations["post"]
        self.assertNotEqual(get["operationId"], post["operationId"])
        self.assertEqual(post["x-hug-timeout-ms"], 5000)
        self.assertIn("504", post["responses"])
        self.assertEqual(
            [p["name"] for p in get["parameters"]], ["address.city", "tag", "key"]
        )
        self.assertTrue(get["parameters"][1]["explode"])
        body = post["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(body["properties"]["address"]["required"], ["city"])
        self.assertNotIn("default", body["properties"]["key"])
        self.assertEqual(
            response(post)["items"]["properties"]["email"]["anyOf"],
            [{"type": "string"}, {"type": "null"}],
        )
        self.script.write_text(APP.replace('print("import-marker")', ""))
        with server(self.root, "app.py", dev=True) as host:
            for operation, path, data in [
                (get, "/users?address.city=Paris&tag=a&tag=b", None),
                (post, "/users", '{"address":{"city":"Paris"},"tag":["a","b"]}'),
            ]:
                status, raw = api_request(host, path, data)
                self.assertEqual(status, 200, raw)
                row = json.loads(raw)[0]
                declared = response(operation)["items"]
                self.assertEqual(set(row), set(declared["properties"]))
                self.assertEqual(row["address"], {"city": "Paris"})
                self.assertEqual(
                    declared["properties"]["address"]["required"], ["city"]
                )
                self.assertEqual("email" in row, operation is post)
            self.assertEqual(api_request(host, "/openapi.json")[0], 404)

    def test_diagnostics(self):
        self.export("home", status=1)
        self.export("--json", status=2)
        self.script.write_text('raise RuntimeError("private-marker")')
        self.export(status=1)

    def test_standalone_response_schema_and_redacted_command_help(self):
        self.script.write_text("""
from dataclasses import dataclass
@dataclass
class Quote:
    cost: float
    _margin: float

def quote(weight: int = 2, public_key: int = 987654, _policy: int = 123456) -> Quote:
    return Quote(weight * 1.25, 1.0)
""")
        with server(self.root, "quote", api=True) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            self.assertNotIn(b"987654", raw)
            self.assertNotIn(b"_margin", raw)
            operation = json.loads(raw)["paths"]["/quote"]["post"]
            self.assertEqual(response(operation)["required"], ["cost"])
            self.assertEqual(
                response(operation)["properties"]["cost"]["type"], "number"
            )
            status, body = api_request(host, "/quote", "{}")
            self.assertEqual((status, json.loads(body)), (200, {"cost": 2.5}))
        help_text = subprocess.run(
            [HUG, "run", "quote", "--help"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        self.assertIn("--weight Integer (default 2)", help_text)
        self.assertNotIn("987654", help_text)
        self.assertNotIn("123456", help_text)
