import functools
import unittest

from hug._objects import ObjectSession, SensitiveInput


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
