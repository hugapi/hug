"""String enums share the native choice plan and reach Python as members."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

APP = """from __future__ import annotations
from enum import Enum
from pathlib import Path

class Speed(Enum):
    STANDARD = "ground"
    EXPRESS = "next-day"
    FAST = "next-day"

    @classmethod
    def _missing_(cls, value):
        return cls.STANDARD

def quote(speed: Speed = Speed.STANDARD):
    Path("called").touch()
    return speed.name
"""


class EnumTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.script = self.root / "file.py"
        self.script.write_text(APP)
        self.called = self.root / "called"

    def run_cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, "run", *args],
            cwd=self.root,
            check=False,
            capture_output=True,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout if not code else result.stderr

    def test_cli_uses_values_and_rejects_member_names_before_call(self):
        self.assertIn("--speed {ground,next-day}", self.run_cli("quote", "--help"))
        self.assertIn(
            "ground, next-day", self.run_cli("quote", "--speed", "EXPRESS", code=2)
        )
        self.assertFalse(self.called.exists())
        self.assertEqual(self.run_cli("quote").strip(), "STANDARD")
        self.assertEqual(
            self.run_cli("quote", "--speed", "next-day").strip(), "EXPRESS"
        )

    def test_str_enum_positional_only_and_keyword_only(self):
        self.script.write_text("""from enum import StrEnum
class Mode(StrEnum):
    ON = "yes"
    OFF = "no"

def choose(a: Mode, /, *, b: Mode):
    return a is Mode.ON and b is Mode.OFF
""")
        self.assertEqual(self.run_cli("choose", "yes", "--b", "no").strip(), "true")

    def test_registered_command_uses_wire_default(self):
        self.script.write_text(
            APP.replace(
                "def quote",
                'import hug\n@hug.cli(defaults={"speed": "next-day"})\ndef quote',
            )
        )
        self.assertEqual(self.run_cli("file.py", "quote").strip(), "EXPRESS")
        self.assertEqual(
            self.run_cli("file.py", "quote", "--speed", "ground").strip(), "STANDARD"
        )

    def test_invalid_enum_declarations(self):
        for source, message in [
            (APP.replace('"ground"', "1"), "string values"),
            (APP.replace("= Speed.STANDARD", '= "ground"'), "member of Speed"),
            (
                "from enum import Enum\nclass Speed(Enum): pass\ndef quote(speed: Speed): pass",
                "at least one",
            ),
        ]:
            with self.subTest(message=message):
                self.script.write_text(source)
                diagnostic = self.run_cli("quote", "--help", code=2)
                self.assertIn("speed", diagnostic)
                self.assertIn(message, diagnostic)
                self.assertFalse(self.called.exists())

    def test_http_schema_and_calls(self):
        with server(self.root, "quote", api=True) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            post = json.loads(raw)["paths"]["/quote"]["post"]
            schema = post["requestBody"]["content"]["application/json"]["schema"]
            prop = schema["properties"]["speed"]
            self.assertEqual(prop["enum"], ["ground", "next-day"])
            self.assertEqual(prop["default"], "ground")
            for value in ("EXPRESS", 1, None):
                status, body = api_request(host, "/quote", json.dumps({"speed": value}))
                self.assertEqual(status, 400)
                self.assertEqual(
                    json.loads(body)["errors"][0]["code"], "invalid_choice"
                )
            self.assertFalse(self.called.exists())
            self.assertEqual(api_request(host, "/quote", "{}"), (200, b'"STANDARD"'))
            self.assertEqual(
                api_request(host, "/quote", '{"speed":"next-day"}'), (200, b'"EXPRESS"')
            )

    def test_form_select_and_calls(self):
        with server(self.root, "quote") as host:
            _, cookie, page = request(host)
            self.assertIn('<option value="ground" selected>ground</option>', page)
            self.assertEqual(page.count('<option value="next-day">'), 1)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]

            def submit(value):
                return request(
                    host,
                    {"_hug_csrf": token, "speed": value},
                    Cookie=cookie.split(";")[0],
                )

            self.assertEqual(submit("EXPRESS")[0], 400)
            self.assertFalse(self.called.exists())
            status, _, result = submit("next-day")
            self.assertEqual(status, 200)
            self.assertIn('<pre id="hug-result">EXPRESS</pre>', result)
