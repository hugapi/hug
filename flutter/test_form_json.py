"""Exercise local form failures through the installed desktop adapter."""

import io
import runpy
import tempfile
import unittest
from contextlib import chdir, redirect_stderr
from pathlib import Path
from types import SimpleNamespace

from hug import _worker

runtime = runpy.run_path(str(Path(__file__).with_name("runtime.py")))
UNKNOWN = {"error": runtime["UNKNOWN"]}
JSON_HINT = {
    "error": "Check that any JSON you supplied is complete and valid. "
    + runtime["UNKNOWN"]
}
BLANK_HINT = {
    **UNKNOWN,
    "errors": {
        "document": "This field was blank. If it should contain JSON, enter a complete value."
    },
}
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

def nullable(document: str | None) -> str:
    return "none" if document is None else json.loads(document)

def pair(document: str, other: str) -> str:
    if other == "internal":
        return json.loads("private-service-response")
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
                self.session,
                self.module,
                path,
                ["read", "echo", "optional", "nullable", "pair"],
                aw,
                None,
            )
        )
        self.assertEqual(self.module.calls, [])

    def submit(self, name="read", **values):
        with redirect_stderr(io.StringIO()) as errors:
            result = self.session.respond(
                {"action": "submit", "id": name, "values": values}
            )
        self.assertEqual(errors.getvalue(), "")
        return result

    def test_omission_is_rejected_before_call_and_can_be_corrected(self):
        self.assertEqual(
            self.submit(),
            {
                "errors": {"document": "document is required."},
                "error": "Check your submission.",
            },
        )
        self.assertEqual(self.module.calls, [])
        valid = '{"name":"Pear"}'
        self.assertEqual(self.submit(document=valid), {"result": "Pear"})
        self.assertEqual(self.module.calls, [valid])

    def test_json_hint_preserves_uncertain_outcome_and_never_replays(self):
        self.assertEqual(self.submit(document=""), BLANK_HINT)
        self.assertEqual(self.submit(document='{"private-canary":'), JSON_HINT)
        valid = '{"name":"Pear"}'
        self.assertEqual(self.submit(document=valid), {"result": "Pear"})
        self.assertEqual(self.module.calls, ["", '{"private-canary":', valid])

    def test_blank_hint_requires_one_matching_required_text_input(self):
        self.assertEqual(self.submit("optional", document=""), JSON_HINT)
        self.assertEqual(self.submit("nullable", document=None), {"result": "none"})
        self.assertEqual(self.submit("nullable", document=""), JSON_HINT)
        for token, reply in (
            ("private-canary", BLANK_HINT),
            ("", JSON_HINT),
            ("internal", UNKNOWN),
        ):
            self.assertEqual(self.submit("pair", document="", other=token), reply)

    def test_only_submitted_json_and_only_this_attempt(self):
        self.assertEqual(self.submit("echo", document=""), {"result": ""})
        self.submit(document="")
        self.assertEqual(
            self.submit(document="denied"),
            {
                "error": "Permission denied. Check earlier operations before trying again."
            },
        )
        for value in ("internal", "plain", "{}"):
            self.assertEqual(self.submit(document=value), UNKNOWN)
        self.assertEqual(
            self.submit(document="", private_token="private-canary"), UNKNOWN
        )
        self.assertEqual(self.submit("optional"), UNKNOWN)
        self.session.shared = True
        self.assertEqual(self.submit(document=""), UNKNOWN)

    def test_protected_replies_keep_failures_private(self):
        self.session.protected = object()
        self.session.account = SimpleNamespace(expired_or_closed=False)
        self.session.access = "test-access"
        message = {"action": "submit", "id": "read", "values": {"document": ""}}
        self.assertEqual(
            self.session.respond({**message, "access": "wrong"}), {"denied": True}
        )
        self.assertEqual(
            self.session.respond({**message, "access": self.session.access}), UNKNOWN
        )
        self.assertEqual(self.module.calls, [""])


if __name__ == "__main__":
    unittest.main()
