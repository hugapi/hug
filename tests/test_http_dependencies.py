"""Request policy, resource ownership and client-scoped substitutions."""

import asyncio
import threading
import unittest
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from functools import wraps
from unittest.mock import patch

import hug


class HTTPRequirements(unittest.TestCase):
    def test_stream_checks_before_first_record(self):
        events = []

        def check(request):
            events.append(request.method)
            return request.get_header("X-Office") == "north"

        app = hug.Group(requires=check)

        @app.stream("/feed", requires=hug.auth.bearer(lambda token: token == "reader"))
        def feed(n: int = 3) -> Iterator[int]:
            events.append("stream")
            yield n

        headers = {"Authorization": "Bearer reader", "X-Office": "north"}
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/feed").status_code, 403)
            for url in ("/feed", "/feed?n=x"):
                denial = client.get(url, headers={"X-Office": "north"})
                self.assertEqual(denial.status_code, 401)
                self.assertEqual(denial.headers["www-authenticate"], "Bearer")
                self.assertEqual(
                    denial.json()["errors"][0]["code"], "missing_credentials"
                )
            self.assertEqual(client.get("/feed?n=x", headers=headers).status_code, 400)
            self.assertEqual(client.get("/feed", headers=headers).content, b"3\n")
        self.assertEqual(events, ["GET"] * 5 + ["stream"])

    def test_one_verifier_different_scopes_group_guard_and_private_provider(self):
        events = []

        def verify(token, *, scopes):
            events.append(("verify", scopes))
            if token == "reader" and scopes == ("inventory:read",):
                return "Ada"
            if token == "owner":
                return "Lin"
            raise PermissionError

        shop = hug.auth.oauth2(
            verify,
            name="Shop",
            authorization_url="/authorize",
            token_url="/token",
            scopes={"inventory:read": "List stock", "inventory:write": "Change stock"},
        )

        def member(request):
            events.append("member")
            return request.get_header("X-Office") == "north"

        def database(request):
            events.append("database")
            return 7

        items = hug.Group(prefix="/items")

        @items.get("/", requires=shop.require("inventory:read"))
        def read() -> int:
            events.append("read")
            return 2

        @items.post(
            "/", requires=shop.require("inventory:write"), provide={"_db": database}
        )
        def update(*, _db) -> int:
            events.append("update")
            return _db

        app = hug.Group(requires=member)
        app.include(items)
        document = hug.openapi(app)
        self.assertFalse(events)
        methods = document["paths"]["/items"]
        self.assertEqual(methods["get"]["security"], [{"Shop": ["inventory:read"]}])
        self.assertEqual(methods["post"]["security"], [{"Shop": ["inventory:write"]}])
        scheme = document["components"]["securitySchemes"]["Shop"]
        self.assertEqual(scheme["type"], "oauth2")
        self.assertEqual(scheme["flows"]["authorizationCode"]["tokenUrl"], "/token")
        reader = {"X-Office": "north", "Authorization": "Bearer reader"}
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/items").status_code, 403)
            self.assertEqual(events, ["member"])
            self.assertEqual(client.get("/items", headers=reader).json(), 2)
            self.assertEqual(
                client.post("/items", headers=reader, json={}).status_code, 403
            )
            self.assertNotIn("database", events)
            owner = {**reader, "Authorization": "Bearer owner"}
            self.assertEqual(client.post("/items", headers=owner, json={}).json(), 7)
            self.assertEqual(
                events[-3:], [("verify", ("inventory:write",)), "database", "update"]
            )
        # The additional guard belongs only to the parent mount.
        with hug.TestClient(items) as client:
            self.assertEqual(
                client.get(
                    "/items", headers={"Authorization": "Bearer reader"}
                ).status_code,
                200,
            )

    def test_builtin_schemes_and_explicit_metadata(self):
        def deny(request):
            raise PermissionError

        for helper, name, schema in (
            (hug.auth.basic, "Basic", {"type": "http", "scheme": "basic"}),
            (hug.auth.bearer, "Bearer", {"type": "http", "scheme": "bearer"}),
            (
                hug.auth.token,
                "Token",
                {"type": "apiKey", "in": "header", "name": "Authorization"},
            ),
            (
                hug.auth.api_key,
                "ApiKey",
                {"type": "apiKey", "in": "header", "name": "X-Api-Key"},
            ),
        ):
            app = hug.Group(requires=helper(lambda *args: True))

            @app.get("/read")
            def read() -> int:
                return 1

            doc = hug.openapi(app)
            self.assertEqual(doc["components"]["securitySchemes"], {name: schema})
            operation = doc["paths"]["/read"]["get"]
            self.assertEqual(operation["security"], [{name: []}])
            challenge = operation["responses"]["401"]
            self.assertIn("WWW-Authenticate", challenge["headers"])
            self.assertIn("application/json", challenge["content"])
            with hug.TestClient(app) as client:
                denial = client.get("/read")
                self.assertEqual(denial.status_code, 401)
                self.assertEqual(
                    denial.headers["www-authenticate"],
                    'Basic realm="hug"' if name == "Basic" else name,
                )

        app = hug.Group(requires=deny)

        @app.get("/read", security={"Shop": {"type": "http", "scheme": "bearer"}})
        def protected() -> int:
            self.fail("metadata cannot authorize a request")

        self.assertNotIn("401", hug.openapi(app)["paths"]["/read"]["get"]["responses"])
        with hug.TestClient(app) as client:
            result = client.get("/read", headers={"Authorization": "Bearer reader"})
            self.assertEqual(result.status_code, 403)

        documents = hug.Group()
        known = {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}

        @documents.get(
            "/read",
            requires=hug.auth.bearer(lambda key: True),
            security={"Staff": known},
        )
        def document() -> int:
            return 1

        doc = hug.openapi(documents)
        self.assertEqual(doc["components"]["securitySchemes"], {"Staff": known})
        self.assertEqual(doc["paths"]["/read"]["get"]["security"], [{"Staff": []}])

    def test_invalid_declarations_and_wrapped_requirements(self):
        with self.assertRaisesRegex(TypeError, "callable"):
            hug.Group(requires=2)
        with self.assertRaisesRegex(TypeError, "scopes"):
            hug.auth.oauth2(
                lambda token: True,
                name="Shop",
                authorization_url="/a",
                token_url="/t",
                scopes={},
            )
        shop = hug.auth.oauth2(
            lambda token, *, scopes: True,
            name="Shop",
            authorization_url="/a",
            token_url="/t",
            scopes={"read": "Read"},
        )
        with self.assertRaisesRegex(ValueError, "scopes"):
            shop.require("write")
        requirement = shop.require("read")

        @wraps(requirement)
        def wrapper(request):
            return None

        app = hug.Group(requires=wrapper)

        @app.get("/read")
        def read() -> int:
            return 1

        self.assertNotIn("security", hug.openapi(app)["paths"]["/read"]["get"])


class MixedProviders(unittest.TestCase):
    def test_reverse_order_and_task_and_thread_ownership(self):
        events = []
        app = hug.Group()

        @contextmanager
        def start(request):
            owner = threading.get_ident()
            events.append("start")
            try:
                yield owner
            finally:
                self.assertEqual(threading.get_ident(), owner)
                events.append("stop")

        @hug.provider(scope="request", provide={"_thread": start})
        @asynccontextmanager
        async def connect(request, *, _thread):
            task = asyncio.current_task()
            self.assertNotEqual(threading.get_ident(), _thread)
            events.append("connect")
            try:
                yield _thread, task
            finally:
                self.assertIs(asyncio.current_task(), task)
                events.append("disconnect")

        @hug.provider(provide={"_db": connect})
        @contextmanager
        def borrow(request, *, _db):
            self.assertEqual(threading.get_ident(), _db[0])
            events.append("borrow")
            try:
                yield _db
            finally:
                self.assertEqual(threading.get_ident(), _db[0])
                events.append("return")

        @app.get("/sync", provide={"_resource": borrow})
        def read(*, _resource) -> int:
            self.assertEqual(threading.get_ident(), _resource[0])
            events.append("sync")
            return 1

        @app.get("/async", provide={"_resource": borrow, "_db": connect})
        async def read_async(*, _resource, _db) -> int:
            self.assertIs(_resource, _db)
            self.assertIs(asyncio.current_task(), _db[1])
            events.append("async")
            return 2

        async def lookup(number: int) -> int:
            return number

        @app.get("/composed", provide={"_resource": borrow})
        @hug.inject(value=lookup)
        def composed(value: int, *, _resource) -> int:
            self.assertEqual(threading.get_ident(), _resource[0])
            events.append("composed")
            return value

        with hug.TestClient(app) as client:
            self.assertFalse(events)
            for value, route in enumerate(("sync", "async", "composed"), 1):
                query = "?number=3" if route == "composed" else ""
                self.assertEqual(client.get("/" + route + query).json(), value)
                self.assertEqual(
                    events,
                    [
                        "start",
                        "connect",
                        "borrow",
                        route,
                        "return",
                        "disconnect",
                        "stop",
                    ],
                )
                events.clear()

    def test_denial_failure_and_cancellation_release_all_scopes(self):
        events = []
        app = hug.Group()

        @asynccontextmanager
        async def open_connection(request):
            try:
                yield "db"
            finally:
                events.append("close")

        @hug.provider(provide={"_db": open_connection})
        @contextmanager
        def checkout(request, *, _db):
            events.append("checkout")
            try:
                yield _db
            finally:
                events.append("release")

        @app.get("/read", provide={"_db": checkout})
        def read(mode: int, *, _db) -> int:
            events.append("read")
            if mode == 1:
                raise PermissionError
            raise RuntimeError("private failure")

        with hug.TestClient(app) as client:
            for mode, expected in ((1, 403), (2, 500)):
                result = client.get("/read?mode=" + str(mode))
                self.assertEqual(result.status_code, expected)
                self.assertNotIn("private failure", result.text)
                self.assertEqual(events, ["checkout", "read", "release", "close"])
                events.clear()

        from concurrent.futures import CancelledError

        from hug._async import AsyncBridge
        from hug._providers import bind, plan

        async def handler(**kwargs):
            self.fail("cancelled acquisition must never dispatch")

        with AsyncBridge() as bridge:
            steps = plan({"_db": checkout}, bridge, async_route=True)
            run = bind(handler, *steps, bridge, propagate=lambda exc: True)
            with (
                patch(
                    "hug._native.cancelled", side_effect=lambda: "checkout" in events
                ),
                self.assertRaises(CancelledError),
            ):
                run()
        self.assertEqual(events, ["checkout", "release", "close"])


class LoaderOverrides(unittest.TestCase):
    def test_per_client_preserves_public_binding_and_nested_checks(self):
        seen = []
        app = hug.Group()

        def load(limit: int = 4) -> int:
            seen.append(limit)
            return limit

        @hug.inject(n=load)
        def count(n: int) -> int:
            return n

        @app.get("/value")
        @hug.inject(value=count)
        def value(value: int) -> int:
            return value

        async def fake(limit: int) -> int:
            seen.append(("fake", limit))
            return 20

        with (
            hug.TestClient(app, overrides={load: fake}) as fixture,
            hug.TestClient(app, overrides={count: lambda: 40}) as constant,
            hug.TestClient(app) as live,
        ):
            self.assertEqual(fixture.get("/value?limit=x").status_code, 400)
            self.assertEqual(fixture.get("/value").json(), 20)
            self.assertEqual(fixture.get("/value?limit=6").json(), 20)
            self.assertEqual(constant.get("/value?limit=6").json(), 40)
            self.assertEqual(live.get("/value?limit=6").json(), 6)
            self.assertEqual(seen, [("fake", 4), ("fake", 6), 6])
        with (
            self.assertRaisesRegex(TypeError, "incompatible loader override"),
            hug.TestClient(app, overrides={load: lambda missing: 1}),
        ):
            self.fail("invalid override reached startup")
