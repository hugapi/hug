import functools
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._objects import ObjectSession, OneTimeRequired, SensitiveInput, StaleSource


def collect(*passwords):
    raise AssertionError


def authenticate(user, api_key):
    raise AssertionError


login = functools.partial(authenticate, "someone")


class Account:
    def __new__(cls, password):
        raise AssertionError


class Callback:
    def __call__(self, secret):
        raise AssertionError


callback = Callback()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.session = ObjectSession()

    def test_sensitive_positions(self):
        for name in ("collect", "login", "Account", "callback"):
            with self.subTest(name=name), self.assertRaises(SensitiveInput):
                self.session.call(__name__, name, ["hidden"], {}, approval="once")
        self.assertEqual(self.session.source(), "")

    def test_embedded_credentials(self):
        for value in (
            {"headers": {"Authorization": "hidden"}},
            [{"X-API-Key": "hidden"}],
            '{"password": "hidden"}',
            b"Bearer hidden",
            "https://name:hidden@example.org/",
            "https://example.org/?access_token=hidden",
            {"token=hidden": 3},
        ):
            with self.subTest(value=value), self.assertRaises(SensitiveInput):
                self.session.call("builtins", "str", [value], {}, approval="once")
        self.assertEqual(self.session.source(), "")

    def test_stale_source_after_one_time_approval(self):
        s = self.session
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "sample.py")
            path.write_text("# old")
            with patch.object(sys.modules[__name__], "__file__", str(path)):
                token = s.call(__name__, "Callback", [], {}, approval="once")
                path.write_text("# changed")
                s.revoke()
                for approval in ("session", "once"):
                    with self.assertRaises(StaleSource):
                        s.call("builtins", "list", [], {}, approval=approval)
                with self.assertRaises(StaleSource):
                    s.source()
                self.assertIsInstance(s.value(token), Callback)
                s.release(token)
                s.reset()
                self.assertEqual(s.history(), [])

    def test_review_effects_before_repeating(self):
        s = self.session
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "output.txt")
            token = s.call(
                "pathlib", "Path", [str(path)], {}, approval="once", label="output"
            )
            for approval in ("session", None):
                with self.assertRaises(OneTimeRequired):
                    s.invoke(token, "write_text", ["new"], {}, approval=approval)
            self.assertFalse(path.exists())
            s.invoke(token, "write_text", ["new"], {}, approval="once")
            self.assertEqual(path.read_text(), "new")
            path.write_text("preserve")
            s.release(token)
            self.assertEqual(
                s.history(),
                [
                    {
                        "label": "output",
                        "callable": "pathlib.Path",
                        "replay": "review",
                        "status": "completed",
                    },
                    {
                        "label": "result_2",
                        "callable": "output.write_text",
                        "replay": "consequential",
                        "status": "completed",
                    },
                ],
            )
            source = s.source()
            run = subprocess.run(
                [sys.executable, "-I", "-c", source], check=False, capture_output=True
            )
            self.assertIn(b"Stopped before output.write_text", run.stderr)
            self.assertEqual(path.read_text(), "preserve")
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    source.replace("raise _builtins.", "# raise _builtins."),
                ],
                check=True,
            )
            self.assertEqual(path.read_text(), "new")

    def test_failed_step_history_does_not_expose_values(self):
        s = self.session
        with self.assertRaises(RuntimeError):
            s.call("builtins", "int", ["unlisted"], {}, approval="once")
        self.assertEqual(s.history()[0]["status"], "failed")
        self.assertNotIn("unlisted", str(s.history()))
        self.assertEqual(s.source(), "")
