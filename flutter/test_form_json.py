"""Exercise local form failures through the installed desktop adapter."""

import io
import runpy
import tempfile
import unittest
from contextlib import chdir, redirect_stderr
from pathlib import Path

from hug import _worker

runtime = runpy.run_path(str(Path(__file__).with_name("runtime.py")))
SOURCE = """
import json

calls = []

def read(document: str) -> str:
    calls.append(document)
    if document == "internal":
        return json.loads("private-service-response")
    if document == "denied":
        raise PermissionError("private-denial")
    if document == "plain":
        raise ValueError("private-error")
    return json.loads(document)["name"]

def optional(document: str = "") -> str:
    return json.loads(document)

def echo(document: str) -> str:
    return document
"""


class FormJson(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        path = Path("app.py").resolve()
        path.write_text(SOURCE)
        self.module = _worker._load(path)
        self.session = runtime["Session"]()
        _worker._async_worker(
            lambda aw: runtime["prepare"](
                self.session, self.module, path, ["read", "echo", "optional"], aw, None
            )
        )
        self.assertEqual(self.module.calls, [])

    def submit(self, document, name="read"):
        with redirect_stderr(io.StringIO()) as errors:
            result = self.session.respond(
                {"action": "submit", "id": name, "values": {"document": document}}
            )
        self.assertEqual(errors.getvalue(), "")
        return result

    def test_json_hint_preserves_uncertain_outcome_and_never_replays(self):
        for value in ("", '{"private-canary":'):
            result = self.submit(value)
            self.assertEqual(
                result,
                {
                    "error": "Check that any JSON you supplied is complete and valid. "
                    + runtime["UNKNOWN"]
                },
            )
        valid = '{"name":"Pear"}'
        self.assertEqual(self.submit(valid), {"result": "Pear"})
        self.assertEqual(self.module.calls, ["", '{"private-canary":', valid])

    def test_only_submitted_json_and_only_this_attempt(self):
        self.assertEqual(self.submit("", "echo"), {"result": ""})
        self.submit("")
        for value in ("internal", "denied", "plain", "{}"):
            self.assertEqual(self.submit(value), {"error": runtime["UNKNOWN"]})
        self.assertEqual(
            self.session.respond({"action": "submit", "id": "optional", "values": {}}),
            {"error": runtime["UNKNOWN"]},
        )
        self.session.shared = True
        self.assertEqual(self.submit(""), {"error": runtime["UNKNOWN"]})


if __name__ == "__main__":
    unittest.main()
