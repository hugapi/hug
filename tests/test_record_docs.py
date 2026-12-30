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
    (block,) = re.findall(
        rf"```{language}\n(.*?)```",
        GUIDE.split("## What source inspection can infer")[0],
        re.DOTALL,
    )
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

    def test_source_and_runtime_agree_on_public_inputs(self):
        source = example("python").replace(
            "def quote", 'import hug\n@hug.post("/quote")\ndef quote'
        )
        path = self.root / "file.py"
        path.write_text('from pathlib import Path\nPath("imported").touch()\n' + source)

        def cli(*args):
            result = subprocess.check_output(
                [HUG, *args],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                timeout=10,
            )
            self.assertNotIn("_rate", result)
            return result

        static = json.loads(cli("inspect", "quote", "--json"))
        self.assertEqual(static["signature"], "(parcel: Parcel) -> str")
        self.assertIn("parcel.address.zip_code", cli("docs", "quote"))
        cli("docs", ".", "--build", "site")
        reference = self.root / "site/reference/file/quote/index.html"
        registered = reference.read_text(encoding="utf-8")
        self.assertIn("parcel.address.zip_code", registered)
        self.assertIn("hug inspect file.py:quote", registered)
        self.assertNotIn("--parcel.address.zip-code", registered)
        self.assertNotIn("--no-parcel.express", registered)
        self.assertNotIn("--null-parcel.discount", registered)
        # The plain function still has a temporary CLI. Check both states
        # without importing either source to build its documentation.
        plain = self.root / "plain.py"
        plain.write_text(example("python"), encoding="utf-8")
        cli("docs", ".", "--build", "both")
        page = self.root / "both/reference/plain/quote/index.html"
        inferred = page.read_text(encoding="utf-8")
        self.assertIn("--parcel.address.zip-code", inferred)
        self.assertIn("--no-parcel.express", inferred)
        self.assertIn("--null-parcel.discount", inferred)
        self.assertFalse((self.root / "imported").exists())
        runtime = json.loads(cli("inspect", "--runtime", "file.py", "--json"))
        self.assertTrue((self.root / "imported").exists())
        inputs = runtime["bindings"][0]["inputs"]
        self.assertEqual(len(inputs), 4)
        for field, live in zip(static["fields"], inputs, strict=True):
            for key in ("name", "default", "required"):
                self.assertEqual(field[key], live[key])
            self.assertEqual(
                field["type"], live["type"].replace("optional[int]", "int | None")
            )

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
                (fields | {"_rate": 1}, "parcel"),
            ]:
                with self.subTest(field=field):
                    status, raw = api_request(
                        host, "/quote", json.dumps({"parcel": payload})
                    )
                    self.assertEqual(status, 400, raw)
                    self.assertNotIn(b"_rate", raw)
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

    def test_page_resets_only_the_destination_on_success(self):
        (self.root / "file.py").write_text(example("python") + example("py"))
        report = subprocess.check_output(
            [HUG, "check", "file.py", "--json"], cwd=self.root, text=True, timeout=10
        )
        diagnostics = json.loads(report)["diagnostics"]
        self.assertEqual(diagnostics, [])
        with server(self.root, "file.py", dev=True) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            session = cookie.split(";")[0]
            payload = {
                "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
                "_hug_form": "quote",
                "parcel.weight": "bad",
                "parcel.address.zip_code": "02139",
                "parcel.discount": "100",
            }
            status, _, page = request(host, payload, Cookie=session)
            self.assertEqual(status, 400)
            self.assertIn('value="02139"', page)
            payload["parcel.weight"] = "37"
            self.assertEqual(request(host, payload, Cookie=session)[0], 303)
            status, _, page = request(host, Cookie=session)
            self.assertEqual(status, 200)
            self.assertIn("4525 cents to 02139", page)
            self.assertIn('value="37"', page)
            self.assertNotIn('value="02139"', page)
            self.assertRegex(
                page, r'<input [^>]*name="parcel.address.zip_code"[^>]* autofocus'
            )
            self.assertNotIn("_rate", page)
