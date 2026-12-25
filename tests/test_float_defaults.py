"""A default belongs to Python. An explicitly supplied number goes through the adapter."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

SOURCE = """\
def quote(weight: float = 2):
    return f"{type(weight).__name__} {weight}"
"""


class FloatDefaults(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "file.py"
        self.app.write_text(SOURCE)

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("Traceback", result.stderr)
        return (result.stderr if status else result.stdout).strip()

    def test_omitted_value_retains_python_type_and_explicit_values_convert(self):
        self.assertIn("--weight Float (default 2)", self.cli("run", "quote", "--help"))
        self.assertEqual(self.cli("run", "quote"), "int 2")
        self.assertEqual(self.cli("run", "quote", "--weight", "2"), "float 2.0")
        self.assertEqual(self.cli("run", "quote", "--weight", "0"), "float 0.0")
        self.app.write_text(SOURCE.replace("float = 2", "float | None = 2, /"))
        self.assertEqual(self.cli("run", "quote"), "int 2")
        self.assertEqual(self.cli("run", "quote", "--null-weight"), "NoneType None")
        self.assertEqual(self.cli("run", "quote", "--weight", "1.25"), "float 1.25")

    def test_cli_override_and_record_field_keep_python_defaults(self):
        self.app.write_text("import hug\n@hug.cli(defaults={'weight': -3})\n" + SOURCE)
        self.assertEqual(self.cli("run", "file.py", "quote"), "int -3")
        self.assertEqual(
            self.cli("run", "file.py", "quote", "--weight", "-3"), "float -3.0"
        )
        binding = json.loads(self.cli("inspect", "--runtime", "file.py", "--json"))[
            "bindings"
        ][0]
        self.assertEqual(binding["inputs"][0]["default"], "-3")
        self.app.write_text("""from dataclasses import dataclass
@dataclass
class Parcel:
    weight: float = 2
def quote(parcel: Parcel): return type(parcel.weight).__name__
""")
        self.assertEqual(self.cli("run", "quote"), "int")
        self.assertEqual(self.cli("run", "quote", "--parcel.weight", "2"), "float")

    def test_only_exact_signed_integer_defaults_and_never_booleans(self):
        for number in [-(2**63), 2**53, 2**53 + 2]:
            self.app.write_text(SOURCE.replace("= 2", f"= {number}"))
            self.assertEqual(self.cli("run", "quote"), f"int {number}")
            self.assertEqual(
                self.cli("run", "quote", "--weight", str(number)),
                f"float {float(number)}",
            )
        for default in ["True", "False", "'2'", str(2**53 + 1), str(2**63), "10**400"]:
            self.app.write_text(SOURCE.replace("= 2", f"= {default}"))
            self.assertIn("weight", self.cli("run", "quote", status=2))

    def test_json_schema_and_submission_and_html_round_trip(self):
        with server(self.root, "quote", api=True) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            body = json.loads(raw)["paths"]["/quote"]["post"]["requestBody"]
            field = body["content"]["application/json"]["schema"]["properties"][
                "weight"
            ]
            self.assertEqual((field["type"], field["default"]), ("number", 2))
            for payload, expected in [({}, "int 2"), ({"weight": 2}, "float 2.0")]:
                status, raw = api_request(host, "/quote", json.dumps(payload))
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw), expected)
            self.assertEqual(api_request(host, "/quote", '{"weight":true}')[0], 400)
        with server(self.root, "quote") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            control = re.search(r'<input [^>]*name="weight"[^>]*>', page)[0]
            value = re.search(r'value="([^"]*)"', control)[1]
            self.assertEqual(value, "2")
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            status, _, page = request(
                host, {"weight": value, "_hug_csrf": token}, Cookie=cookie.split(";")[0]
            )
            self.assertEqual(status, 200)
            self.assertIn("float 2.0", page)
