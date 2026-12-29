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

    def test_version_header_conflict_before_write(self):
        route = self.route("post", "/v1/update", ())
        route[2][0].__hug_version__ = "1"
        client = _native.fixture_routes([route])
        self.assertEqual(
            client.request(
                "POST", "/v1/update", [*JSON, ("X-Api-Version", "2")], b"{}"
            )[0],
            400,
        )
        self.assertFalse(self.calls)
        self.assertEqual(
            client.request(
                "POST", "/v1/update", [*JSON, ("X-Api-Version", "1")], b"{}"
            )[0],
            200,
        )
        self.assertEqual(len(self.calls), 1)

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

    def test_specific_path_owns_methods_and_guards_in_either_order(self):
        routes = [
            self.route("get"),
            self.route("put"),
            self.route("get", "/items/7", ()),
        ]
        for order in (routes, routes[::-1]):
            client = _native.fixture_routes(order)
            for path in ("/items/7", "/items/8"):
                for header in [
                    ("Host", "other.invalid"),
                    ("Origin", "https://other.invalid"),
                ]:
                    self.assertEqual(client.request("GET", path, [header], b"")[0], 403)
            for method in ("HEAD", "OPTIONS", "PUT"):
                status, headers, _ = client.request(method, "/items/7", JSON, b"{}")
                self.assertEqual((status, dict(headers)["allow"]), (405, "GET"))
            self.assertEqual(self.calls, [])
            self.assertEqual(client.request("GET", "/items/7", [], b"")[0], 200)
            self.assertEqual(self.calls.pop(), ("get", {}))
            self.assertEqual(client.request("PUT", "/items/8", JSON, b"{}")[0], 200)
            self.assertEqual(self.calls.pop(), ("put", {"item": 8}))

    def test_more_specific_pattern_never_retries_the_broader_handler(self):
        section = ("section", "str", [], None, False, False, True)
        slug = ("slug", *section[1:])
        routes = [
            self.route("get", "/{section}/{slug}", (section, slug)),
            self.route("get", ITEM, (NUMBER,)),
        ]
        for order in (routes, routes[::-1]):
            client = _native.fixture_routes(order)
            for expected, path, headers in [
                (400, "/items/bad", []),
                (403, "/items/7", [("Authorization", "deny")]),
                (500, "/items/7", [("Authorization", "fail")]),
            ]:
                self.assertEqual(client.request("GET", path, headers, b"")[0], expected)
            self.assertEqual(self.calls, [])
            self.assertEqual(client.request("GET", "/items/7", [], b"")[0], 200)
            self.assertEqual(self.calls.pop(), ("get", {"item": 7}))
            self.assertEqual(client.request("GET", "/books/bad", [], b"")[0], 200)
            self.assertEqual(
                self.calls.pop(), ("get", {"section": "books", "slug": "bad"})
            )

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

    def test_ambiguous_path_fails_without_invocation(self):
        for path in ("/items/{other}", "/{other}/7"):
            routes = [
                self.route("get"),
                self.route("put", path, [("other", *NUMBER[1:])]),
            ]
            for order in (routes, routes[::-1]):
                with self.assertRaisesRegex(OSError, "Overlapping routes"):
                    _native.fixture_routes(order)
        self.assertEqual(self.calls, [])

    def mixed(self, kind):
        fields = (
            NUMBER,
            LABEL,
            ("version", "int", [], None, False, False, True),
            ("locale", "str", [], None, False, False, True),
            ("preview", "bool", [], False, False, False, False),
        )
        return self.route(
            kind,
            fields=fields,
            inputs={
                "version": ("header", "X-Version"),
                "locale": ("cookie", "Locale"),
                "preview": ("query", "dry-run"),
            },
        )

    def test_explicit_text_locations_use_the_same_typed_plan(self):
        client = _native.fixture_routes([self.mixed("patch"), self.mixed("delete")])
        headers = [("x-VERSION", "42"), ("Cookie", 'other=secret; Locale="a+=%2F"')]
        for method, target, extra, body in (
            ("PATCH", "/items/7?dry-run=true", JSON, b'{"label":"red"}'),
            ("DELETE", "/items/7?dry-run=true&label=red", [], b""),
        ):
            status, _, content = client.request(method, target, headers + extra, body)
            self.assertEqual(status, 200, content)
            self.assertEqual(
                json.loads(content),
                [
                    method.lower(),
                    {
                        "version": 42,
                        "locale": "a+=%2F",
                        "preview": True,
                        "item": 7,
                        "label": "red",
                    },
                ],
            )
        status, _, content = client.request("PATCH", "/items/7", headers + JSON, b"{}")
        self.assertEqual(status, 200)
        self.assertNotIn("preview", json.loads(content)[1])

    def test_mapped_inputs_reject_duplicates_missing_or_wrong_source(self):
        client = _native.fixture_routes([self.mixed("patch"), self.mixed("delete")])
        version = ("X-Version", "12")
        cookie = ("Cookie", "Locale=private")
        valid = [version, cookie]
        for suffix, headers, body in (
            ("", [version], b"{}"),
            ("", [cookie], b"{}"),
            ("", [version, ("Cookie", "locale=private")], b"{}"),
            ("", [version, ("Cookie", "Locale=private; Locale=2")], b"{}"),
            ("", [version, ("Cookie", 'Locale="private')], b"{}"),
            ("", valid + [cookie], b"{}"),
            ("", valid + [("x-version", "12")], b"{}"),
            ("", [("X-Version", "private"), cookie], b"{}"),
            ("", valid, b'{"version":12}'),
            ("", [cookie], b'{"version":12}'),
            ("", valid, b'{"preview":false}'),
            ("?dry-run=true&dry-run=true", valid, b"{}"),
            ("?dry-run=invalid", valid, b"{}"),
            ("?preview=true", valid, b"{}"),
            ("?locale=private", valid, b"{}"),
        ):
            with self.subTest(suffix=suffix, headers=headers, body=body):
                status, _, result = client.request(
                    "PATCH", "/items/1" + suffix, JSON + headers, body
                )
                self.assertEqual(status, 400)
                self.assertNotIn(b"private", result)
                self.assertTrue(json.loads(result)["errors"])
        for suffix, headers, body in (
            ("?locale=private", [version], b""),
            ("?version=12", valid, b""),
            ("?preview=true", valid, b""),
            ("", valid, b'{"version":12}'),
        ):
            status, _, result = client.request(
                "DELETE", "/items/1" + suffix, headers, body
            )
            self.assertEqual(status, 400)
            self.assertNotIn(b"private", result)
        self.assertEqual(self.calls, [])

    def test_conflicting_or_invalid_sources_fail_during_planning(self):
        fields = (NUMBER, LABEL, ("locale", "str", [], None, False, False, True))
        for inputs in (
            {"item": ("cookie", "id")},
            {"locale": ("header", "X-Name"), "label": ("header", "x-name")},
            {"locale": ("query", "label")},
            {"unknown": ("query", "title")},
            {"label": ("cookie", "invalid;key")},
            {"label": ("header", "bad name")},
        ):
            with self.subTest(inputs=inputs), self.assertRaises(_native.PlanError):
                _native.fixture_routes(
                    [self.route("get", fields=fields, inputs=inputs)]
                )
        self.assertEqual(self.calls, [])
