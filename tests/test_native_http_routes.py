"""Exercise the native boundary independently of decorator spelling."""

import json
import unittest

from hug import _native


JSON = [("Content-Type", "application/json")]
ITEM = "/items/{item}"
NUMBER = ("item", "int", [], None, False, False, True)
LABEL = ("label", "str", [], "untitled", False, True, False)


class HttpRoutes(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def route(self, kind, path=ITEM, fields=(NUMBER, LABEL), inputs=None):
        def handler(auth, **values):
            if auth == "deny":
                raise PermissionError("private")
            if auth == "fail":
                raise RuntimeError("private")
            self.calls.append((kind, values))
            return [kind, values]

        if inputs is not None:
            handler.__hug_http_inputs__ = inputs
        plan = (handler, kind, "", list(fields))
        return kind, path, plan, None, None, None, None

    def test_shared_path_and_explicit_methods(self):
        verbs = ("head", "put", "delete", "options", "patch", "post", "get")
        for order in (verbs, reversed(verbs)):
            client = _native.fixture_routes([self.route(kind) for kind in order])
            for kind in verbs:
                with self.subTest(kind=kind):
                    args = ("/items/7?label=blue", [], b"")
                    if kind in {"put", "patch", "post"}:
                        args = ("/items/7", JSON, b'{"label":"blue"}')
                    status, _, body = client.request(kind.upper(), *args)
                    self.assertEqual(status, 200)
                    expected = {"item": 7, "label": "blue"}
                    self.assertEqual(self.calls.pop(), (kind, expected))
                    if kind == "head":
                        self.assertEqual(body, b"")
                    else:
                        self.assertEqual(json.loads(body), [kind, expected])
            status, headers, _ = client.request("TRACE", "/items/7", [], b"")
            self.assertEqual(status, 405)
            self.assertEqual(
                set(dict(headers)["allow"].split(", ")), {k.upper() for k in verbs}
            )
            self.assertEqual(self.calls, [])

    def test_no_implicit_calls(self):
        for kinds in (["get"], ["post"], ["put", "get", "delete"]):
            client = _native.fixture_routes([self.route(k) for k in kinds])
            for method in ("HEAD", "OPTIONS"):
                status, headers, body = client.request(method, "/items/7", [], b"")
                self.assertEqual((status, body), (405, b""))
                self.assertEqual(
                    set(dict(headers)["allow"].split(", ")), {k.upper() for k in kinds}
                )
        self.assertEqual(self.calls, [])

    def test_patch_omission_and_null_are_distinct(self):
        client = _native.fixture_routes([self.route("patch")])
        for body in (b"{}", b'{"label":null}'):
            self.assertEqual(client.request("PATCH", "/items/3", JSON, body)[0], 200)
        self.assertEqual(
            self.calls,
            [
                ("patch", {"item": 3}),
                ("patch", {"item": 3, "label": None}),
            ],
        )

    def test_denial_and_failure(self):
        client = _native.fixture_routes([self.route("put")])
        for status, suffix, headers, body in (
            (403, "", JSON + [("Authorization", "deny")], b"{}"),
            (500, "", JSON + [("Authorization", "fail")], b"{}"),
            (403, "", JSON + [("Origin", "https://elsewhere.invalid")], b"{}"),
            (403, "", JSON + [("Host", "elsewhere.invalid")], b"{}"),
            (400, "", JSON + [("Authorization", "a"), ("Authorization", "b")], b"{}"),
            (400, "?label=red", JSON, b'{"label":"blue"}'),
            (400, "", JSON, b'{"item":3}'),
            (400, "", JSON, b'{"label":"a","label":"b"}'),
            (415, "", [], b"{}"),
            (413, "", JSON, b"x" * 65537),
        ):
            result, _, content = client.request(
                "PUT", "/items/3" + suffix, headers, body
            )
            self.assertEqual(result, status)
            self.assertNotIn(b"private", content)
        self.assertEqual(self.calls, [])

    def test_duplicate_registration(self):
        with self.assertRaisesRegex(OSError, "Duplicate PUT"):
            _native.fixture_routes([self.route("put"), self.route("put")])
