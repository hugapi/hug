"""Dependency planning is inert. Acquisition belongs to a client or a call."""

import asyncio
import tempfile
import time
import unittest
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from types import SimpleNamespace

from hug import provider
from hug._async import AsyncBridge
from hug._lifespan import resources
from hug._providers import bind, is_provider, plan
from test_runtime import api_request, server


class ProviderGraphs(unittest.TestCase):
    def test_cached_diamond_and_per_use_values_are_client_local(self):
        events = []

        @provider(scope="application")
        @contextmanager
        def catalog():
            events.append("open")
            try:
                yield "live"
            finally:
                events.append("close")

        @provider(scope="request", provide={"_catalog": catalog})
        def actor(request, *, _catalog):
            events.append(request.authorization)
            return (_catalog, request.authorization)

        @provider(scope="invocation", provide={"_actor": actor})
        def session(request, *, _actor):
            return [_actor]

        providers = {"_first": session, "_second": session, "_actor": actor}

        def handler(*, _first, _second, _actor):
            self.assertIsNot(_first, _second)
            self.assertIs(_first[0], _actor)
            self.assertIs(_second[0], _actor)
            return _actor

        with AsyncBridge() as live, AsyncBridge() as fake:
            fake.provider_overrides = {catalog: lambda: "fixture"}
            first = bind(handler, *plan(providers, live, async_route=False), live)
            second = bind(handler, *plan(providers, fake, async_route=False), fake)
            extra = plan({"_catalog": catalog}, live, async_route=False)
            read = bind(lambda _catalog: _catalog, *extra, live)
            self.assertEqual(events, [])
            with resources((), live), resources((), fake):
                self.assertEqual(read(), "live")
                self.assertEqual(first("Ada"), ("live", "Ada"))
                self.assertEqual(second("Ada"), ("fixture", "Ada"))
                self.assertEqual(first("Lin"), ("live", "Lin"))
                self.assertEqual(events, ["open", "Ada", "Ada", "Lin"])
            self.assertEqual(events[-1], "close")
            self.assertFalse(live.application_values)
            self.assertFalse(fake.application_values)

    def test_application_shutdown_preserves_client_errors(self):
        @provider(scope="application")
        def directory():
            return {}

        with AsyncBridge() as bridge:
            plan({"_directory": directory}, bridge, async_route=False)
            with (
                self.assertRaisesRegex(AssertionError, "client failure"),
                resources((), bridge),
            ):
                raise AssertionError("client failure")
            self.assertFalse(bridge.application_values)

    def test_transitive_identity_and_override_cycle(self):
        def member(request):
            self.fail("Discovery must never acquire")

        @provider(provide={"_member": member})
        def owner(request, *, _member):
            return _member

        entry = SimpleNamespace(provide={"_owner": owner})
        self.assertTrue(is_provider([entry], member))
        self.assertFalse(is_provider([entry], self.fail))
        with AsyncBridge() as bridge:
            bridge.provider_overrides = {member: owner}
            with self.assertRaisesRegex(TypeError, "Provider cycle"):
                plan(entry.provide, bridge, async_route=False)

    def test_reject_invalid_graphs_before_startup(self):
        def actor(request):
            self.fail("Planning must never acquire")

        @provider(scope="application", provide={"_actor": actor})
        def leak(*, _actor):
            return _actor

        @provider(provide={"_missing": actor})
        def typo(request, *, _actor):
            return _actor

        with self.assertRaisesRegex(ValueError, "scope"):
            provider(scope="session")
        with self.assertRaisesRegex(ValueError, "private"):
            provider(provide={"actor": actor})
        for fn, message in ((leak, "application dependencies"), (typo, "_missing")):
            with self.assertRaisesRegex(TypeError, message):
                plan({"_resource": fn}, None, async_route=True)
        with self.assertRaisesRegex(TypeError, "identity"):
            plan({"_actor": leak}, None, async_route=False, identity=True)

    def test_mixed_application_shutdown_in_reverse_on_owning_task(self):
        events = []

        def lifespan():
            events.append("start")
            yield
            events.append("stop")

        @provider(scope="application")
        @contextmanager
        def database():
            events.append("database")
            try:
                yield "db"
            finally:
                events.append("closed database")

        @provider(scope="application", provide={"_db": database})
        @asynccontextmanager
        async def client(*, _db):
            owner = asyncio.current_task()
            events.append("client")
            try:
                yield _db
            finally:
                await asyncio.sleep(0)
                self.assertIs(asyncio.current_task(), owner)
                events.append("closed client")

        with AsyncBridge() as bridge:
            route = plan({"_client": client}, bridge, async_route=True)
            read = bind(lambda _client: _client, *route, bridge)
            with resources((lifespan,), bridge):
                self.assertEqual(read(), "db")
                self.assertEqual(read(), "db")
            self.assertFalse(bridge.application_values)
        self.assertEqual(
            events,
            ["start", "database", "client", "closed client", "closed database", "stop"],
        )

    def test_cleanup_failure_is_private_and_releases_earlier_dependencies(self):
        events = []

        @provider(scope="application")
        @contextmanager
        def database():
            try:
                yield "db"
            finally:
                events.append("closed")

        @provider(scope="application", provide={"_db": database})
        @contextmanager
        def fail(*, _db):
            yield _db
            raise ValueError("sensitive account")

        with AsyncBridge() as bridge:
            plan({"_client": fail}, bridge, async_route=False)
            with (
                self.assertRaisesRegex(RuntimeError, "Application provider") as error,
                resources((), bridge),
            ):
                pass
            self.assertNotIn("sensitive", str(error.exception))
            self.assertFalse(bridge.application_values)
        self.assertEqual(events, ["closed"])

    def test_async_startup_failure_releases_only_acquired_values(self):
        events = []

        @provider(scope="application")
        @asynccontextmanager
        async def pool():
            task = asyncio.current_task()
            events.append("open")
            try:
                yield 42
            finally:
                await asyncio.sleep(0)
                self.assertIs(task, asyncio.current_task())
                events.append("close")

        @provider(scope="application", provide={"_pool": pool})
        async def fail(*, _pool):
            events.append(_pool)
            raise ValueError("sensitive account")

        with AsyncBridge() as bridge:
            plan({"_db": fail}, bridge, async_route=True)
            with (
                self.assertRaisesRegex(RuntimeError, "Application provider") as error,
                resources((), bridge),
            ):
                self.fail("Startup failed")
            self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(events, ["open", 42, "close"])

    def test_two_users_denial_failure_and_cancellation_over_http(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text(APP)
            events = root / "events"
            with server(root, "app.py", dev=True) as host:
                self.assertEqual(events.read_text().splitlines(), ["start", "pool"])
                self.assertEqual(api_request(host, "/who?_actor=other")[0], 400)
                expected = ["start", "pool"]
                for user, status in [
                    ("A", 200),
                    ("denied", 403),
                    ("fail", 500),
                    ("B", 200),
                    ("slow", 504),
                ]:
                    code, body = api_request(host, "/who", Authorization=user)
                    self.assertEqual(code, status, body)
                    self.assertNotIn(b"sensitive", body)
                    expected += ["connect", "enter"]
                    if status == 200:
                        expected.append("read")
                        self.assertEqual(body, {"A": b'"Ada"', "B": b'"Lin"'}[user])
                    expected += ["exit", "disconnect"]
                    deadline = time.monotonic() + 3
                    while (
                        len(events.read_text().splitlines()) < len(expected)
                        and time.monotonic() < deadline
                    ):
                        time.sleep(0.01)
                    self.assertEqual(events.read_text().splitlines(), expected)


APP = """
import asyncio
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
import hug
from hug import provider

def event(name):
    with Path("events").open("a") as log:
        print(name, file=log)

@hug.lifespan
def setup():
    event("start")
    yield

@provider(scope="application")
@asynccontextmanager
async def pool():
    event("pool")
    yield {"A": "Ada", "B": "Lin"}

@provider(scope="request", provide={"_pool": pool})
@contextmanager
def connection(request, *, _pool):
    event("connect")
    try:
        yield _pool
    finally:
        event("disconnect")

@provider(scope="request", provide={"_conn": connection})
@asynccontextmanager
async def transaction(request, *, _conn):
    event("enter")
    try:
        yield _conn
    finally:
        await asyncio.sleep(0)
        event("exit")

@provider(provide={"_tx": transaction})
async def actor(request, *, _tx):
    token = request.authorization
    if token == "slow":
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            return "late"
    if token == "fail":
        raise ValueError("sensitive")
    if token not in _tx:
        raise PermissionError("sensitive")
    return _tx[token]

@hug.get("/who", provide={"_actor": actor, "_tx": transaction}, timeout_ms=500)
async def who(*, _actor, _tx):
    event("read")
    return _actor
"""
