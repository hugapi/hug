"""Exercise the dataclass example verbatim against the installed adapters."""

import json
import os
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

GUIDE = (Path(__file__).resolve().parents[1] / "docs/records.md").read_text(
    encoding="utf-8"
)


def example(language):
    (block,) = re.findall(rf"```{language}\n(.*?)```", GUIDE, re.DOTALL)
    return block


class RecordDocsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "file.py").write_text(example("python"), encoding="utf-8")

    def test_direct_call(self):
        api = runpy.run_path(str(self.root / "file.py"))
        parcel = api["Parcel"](2, api["Address"]("02139"))
        self.assertEqual(api["quote"](parcel), "650 cents to 02139")

    def test_printed_commands_and_private_rate(self):
        commands = example("sh").splitlines()
        outputs = []
        for command in commands:
            program, *args = shlex.split(command)
            self.assertEqual(program, "hug")
            outputs.append(
                subprocess.check_output(
                    [HUG, *args],
                    cwd=self.root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    text=True,
                    timeout=10,
                ).strip()
            )
        help_text, *quotes = outputs
        for flag in (
            "--parcel.weight",
            "--parcel.address.zip-code",
            "--no-parcel.express",
            "--null-parcel.discount",
        ):
            self.assertIn(flag, help_text)
        self.assertNotIn("rate", help_text)
        self.assertEqual(
            quotes,
            ["650 cents to 02139", "150 cents to 02139", "Check discount for 02139"],
        )

    def test_nested_body_and_schema(self):
        body = example("json")
        fields = json.loads(body)["parcel"]
        with server(self.root, "quote", api=True) as host:
            status, raw = api_request(host, "/quote", body)
            self.assertEqual(status, 200, raw)
            self.assertEqual(json.loads(raw), "250 cents to 02139")
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            self.assertNotIn(b"_rate", raw)
            operation = json.loads(raw)["paths"]["/quote"]["post"]
            request_type = operation["requestBody"]["content"]["application/json"][
                "schema"
            ]
            self.assertEqual(request_type["required"], ["parcel"])
            parcel = request_type["properties"]["parcel"]
            self.assertCountEqual(parcel["required"], ["weight", "address"])
            address = parcel["properties"]["address"]
            self.assertEqual(address["required"], ["zip_code"])
            self.assertEqual(address["properties"]["zip_code"]["type"], "string")

            for payload, field in [
                (fields | {"weight": "2"}, "parcel.weight"),
                (fields | {"address": {}}, "parcel.address.zip_code"),
                (fields | {"_rate": 1}, "parcel._rate"),
            ]:
                with self.subTest(field=field):
                    status, raw = api_request(
                        host, "/quote", json.dumps({"parcel": payload})
                    )
                    self.assertEqual(status, 400, raw)
                    self.assertIn(
                        field, [issue["field"] for issue in json.loads(raw)["errors"]]
                    )

    def test_json_keys_must_be_unique_and_nested(self):
        with server(self.root, "quote", api=True) as host:
            for body in (
                '{"parcel":{"weight":2,"address":{"zip_code":"02139","zip_code":"02140"}}}',
                '{"parcel":{"weight":2,"address":{"zip_code":"02139"}},"parcel.weight":3}',
                '{"parcel":{"weight":2,"address":{"zip_code":"02139"},"address.zip_code":"02140"}}',
            ):
                with self.subTest(body=body):
                    self.assertEqual(api_request(host, "/quote", body)[0], 400)

    def test_grouped_form_preserves_the_zip_code(self):
        with server(self.root, "quote") as host:
            status, cookie, html = request(host)
            self.assertEqual(status, 200)
            self.assertIn("<legend>Parcel</legend>", html)
            self.assertIn("<legend>Address</legend>", html)
            self.assertIn("Zip Code", html)
            self.assertNotIn("_rate", html)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            data = {
                "_hug_csrf": token,
                "parcel.weight": "2",
                "parcel.address.zip_code": "02139",
                "parcel.express": "true",
                "parcel.discount": "100",
            }
            for expected in ("650 cents to 02139", "250 cents to 02139"):
                status, _, result = request(host, data, Cookie=cookie.split(";")[0])
                self.assertEqual(status, 200, result[-800:])
                self.assertIn(expected, result)
                data.pop("parcel.express", None)
                data["parcel.discount"] = "0"
