"""Exercise both signatures against an installed wheel."""

import inspect
import sys
import unittest
from dataclasses import dataclass
from types import ModuleType
from unittest.mock import patch

import hug


@dataclass
class Article:
    number: int


class Composition(unittest.TestCase):
    def test_article(self):
        calls = []

        def load_article(article_id: int) -> Article:
            calls.append(article_id)
            return Article(article_id)

        def comments(article: Article, *, limit: int = 2) -> list[str]:
            """Public comments."""
            return [str(article.number)][:limit]

        before = inspect.signature(comments), comments.__annotations__, comments.__doc__
        self.assertIs(hug.inject(article=load_article)(comments), comments)
        self.assertEqual(
            before,
            (inspect.signature(comments), comments.__annotations__, comments.__doc__),
        )
        article = Article(42)
        self.assertEqual(comments(article), ["42"])
        with self.assertRaises(TypeError):
            comments(article_id=42)
        managed = hug.managed()(comments)
        self.assertEqual(managed(article), ["42"])
        self.assertEqual(managed(article=article), ["42"])
        with self.assertRaises(TypeError):
            managed(article, article_id=42)
        self.assertIn("errors", managed(article_id=42, limit="oops"))
        self.assertEqual(calls, [])
        self.assertEqual(hug.call(comments, article_id="42"), ["42"])
        self.assertEqual(managed(article_id=42), ["42"])
        self.assertEqual(calls, [42, 42])

    def test_two_nested(self):
        calls = []

        def lookup(code: int) -> str:
            calls.append(code)
            return str(code)

        @hug.inject(city=lookup)
        def location(city: str, *, country: str = "US") -> str:
            return city + country

        @hug.inject(
            origin=hug.bind(location, prefix="from_"),
            destination=hug.bind(location, prefix="to_"),
        )
        @hug.managed()
        def journey(origin: str, destination: str) -> str:
            return origin + destination

        self.assertIn("errors", journey(from_code="1", to_code="?"))
        self.assertEqual(calls, [])
        self.assertEqual(journey(from_code="1", to_code="2", to_country="CA"), "1US2CA")
        self.assertEqual(calls, [1, 2])

    def test_provider_and_spoofing(self):
        mod = ModuleType("composition_fixture")
        with patch.dict(sys.modules, {mod.__name__: mod}):
            exec(  # noqa: S102 - isolated fixture module
                """import hug
events = []
def identify(request):
    if request.authorization != "allowed":
        raise PermissionError
    return "trusted"
def load(article_id: int, *, _actor) -> str:
    events.append(_actor)
    return str(article_id)
@hug.post("/comments", provide={"_actor": identify})
@hug.inject(article=load)
@hug.managed()
def comments(article: str) -> str:
    return article
""",
                vars(mod),
            )
            with self.assertRaises(PermissionError):
                mod.comments(article="spoof")
            with hug.TestClient(mod) as client:
                for extra in ({"article": "spoof"}, {"_actor": "spoof"}):
                    self.assertEqual(
                        client.post(
                            "/comments", json={"article_id": 2, **extra}
                        ).status_code,
                        400,
                    )
                self.assertEqual(
                    client.post("/comments", json={"article_id": 2}).status_code, 403
                )
                self.assertEqual(mod.events, [])
                self.assertEqual(
                    client.post(
                        "/comments",
                        json={"article_id": 2},
                        headers={"Authorization": "allowed"},
                    ).json(),
                    "2",
                )
                self.assertEqual(mod.events, ["trusted"])

    def test_registration_order_identity_and_denial(self):
        for outside in (True, False):
            mod = ModuleType("stack")
            with patch.dict(sys.modules, stack=mod):
                decorators = [
                    "@hug.managed()",
                    "@hug.cli()",
                    '@hug.post("/read")',
                    "@hug.inject(article=load)",
                ]
                if outside:
                    decorators.reverse()
                exec(  # noqa: S102 - isolated fixture module
                    """import hug
events = []
def load(article_id: int) -> str:
    events.append(article_id)
    return str(article_id)
"""
                    + "\n".join(decorators)
                    + """
def read(article: str) -> str:
    return article
""",
                    vars(mod),
                )
                self.assertEqual(mod.read(article_id="42"), "42")
                with hug.TestClient(mod) as client:
                    self.assertEqual(
                        client.post("/read", json={"article_id": 3}).json(), "3"
                    )
                self.assertEqual(mod.events, [42, 3])

        def identity(n: int = 1) -> int:
            """An ordinary function."""
            return n

        for register in (
            hug.require(lambda n: n > 0, field="n", message="Positive"),
            hug.ensure(lambda result: result > 0),
            hug.cli(),
            hug.post("/identity"),
        ):
            self.assertIs(register(identity), identity)
            self.assertEqual(identity(-2), -2)
            self.assertEqual(identity.__defaults__, (1,))

        @hug.managed(requires=lambda: False)
        @hug.inject(article=article_lookup)
        def denied(article: Article):
            return article

        with self.assertRaises(PermissionError):
            denied(Article(42))

    def test_a_group_callback_stays_with_the_group(self):
        events = []
        group = hug.Group("setup", callback=lambda: events.append("setup"))

        @group.cli()
        @hug.inject(article=article_lookup)
        def show(article: Article) -> int:
            return article.number

        self.assertEqual(show(Article(1)), 1)
        self.assertEqual(hug.call(show, Article(1)), 1)
        self.assertEqual(events, [])

    def test_registered_http_constraints_survive_composition(self):
        def load(code: str) -> str:
            return code

        @hug.post("/constrained", args={"code": int})
        @hug.inject(item=load)
        def show(item: str) -> str:
            return item

        with self.assertRaisesRegex(ValueError, "args="):
            hug.call(show, code="invalid")
        with self.assertRaisesRegex(ValueError, "args="):
            hug.call(show, item="existing")

        hug.post("/lookup", args={"code": int})(load)
        with self.assertRaisesRegex(ValueError, "policy"):
            hug.call(show, code="42")

    def test_invalid_graph(self):
        def pair(a: Article, b: Article):
            pass

        with self.assertRaisesRegex(ValueError, "pair.a.*pair.b.*prefix"):
            hug.call(hug.inject(a=article_lookup, b=article_lookup)(pair))

        def recursive(item: Article) -> Article:
            return item

        with self.assertRaisesRegex(ValueError, "cycle"):
            hug.call(hug.inject(item=recursive)(recursive))

        def wrong(item: str):
            pass

        with self.assertRaisesRegex(TypeError, "wrong.item"):
            hug.call(hug.inject(item=article_lookup)(wrong))

    def test_async_validation_cleanup_and_aliases(self):
        import asyncio

        events = []

        @hug.require(
            lambda offset: offset >= 0, field="offset", message="Use zero or more"
        )
        async def pagination(*, offset: int = 0, limit: int = 20) -> int:
            events.append((offset, limit))
            return offset + limit

        @hug.inject(page=hug.bind(pagination, aliases={"offset": "start"}))
        def end(page: int) -> int:
            return page

        with self.assertRaises(hug.InputError) as error:
            asyncio.run(hug.call(end, start="-1"))
        self.assertEqual(error.exception.field, "start")
        self.assertEqual(events, [])
        self.assertEqual(asyncio.run(hug.call(end, start="1")), 21)
        self.assertEqual(events, [(1, 20)])

        async def load(code: int) -> str:
            try:
                events.append(code)
                await asyncio.Event().wait()
            finally:
                events.append("closed")

        @hug.managed()
        @hug.inject(item=load)
        async def use(item: str):
            events.append("handler")

        async def cancel():
            task = asyncio.create_task(use(code=3))
            await asyncio.sleep(0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        asyncio.run(cancel())
        self.assertEqual(events[-2:], [3, "closed"])

    def test_async_provider_projection(self):
        m = ModuleType("compose_demo")
        with patch.dict(sys.modules, compose_demo=m):
            exec(  # noqa: S102 - isolated fixture module
                """from contextlib import asynccontextmanager
import hug
from dataclasses import dataclass
events=[]
@dataclass
class View:
    name:str
    _private:str
@asynccontextmanager
async def owner(request):
    events.append('enter')
    try:
        yield 'private-canary'
    finally:
        events.append('exit')
async def load(article_id:int, *, _actor) -> str:
    events.append('load')
    if article_id==0:raise ValueError(_actor)
    return str(article_id)
@hug.post('/view',provide={'_actor':owner})
@hug.inject(article=load)
async def view(article:str, *, _actor)->View:
    events.append('view')
    return View(article,_actor)
""",
                vars(m),
            )
            with hug.TestClient(m) as client:
                response = client.post("/view", json={"article_id": 1})
                self.assertEqual(response.json(), {"name": "1"})
                self.assertEqual(m.events, ["enter", "load", "view", "exit"])
                m.events.clear()
                response = client.post("/view", json={"article_id": 0})
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(b"private-canary", response.content)
                self.assertEqual(m.events, ["enter", "load", "exit"])

    def test_shortcut_cannot_skip_postcondition_input(self):
        @hug.ensure(lambda result, article_id: result == article_id)
        @hug.inject(article=article_lookup)
        def show(article: Article) -> int:
            return article.number

        self.assertEqual(hug.call(show, article_id=1), 1)
        with self.assertRaisesRegex(ValueError, "result check"):
            hug.call(show, Article(1))

    def test_dotted_correction(self):
        def lookup(addr: str) -> str:
            raise hug.InputError("addr.n", "Check the number.")

        @hug.inject(item=hug.bind(lookup, prefix="from_"))
        def use(item: str):
            return item

        with self.assertRaises(hug.InputError) as caught:
            hug.call(use, from_addr="here")
        self.assertEqual(caught.exception.field, "from_addr.n")

    def test_disconnect_waits_for_sync_loader(self):
        import asyncio
        import threading

        started, release = threading.Event(), threading.Event()
        events = []

        def blocked(code: int) -> str:
            started.set()
            release.wait(5)
            events.append("finished")
            raise ValueError("late failure")

        @hug.inject(item=blocked)
        async def use(item: str):
            events.append("handler")

        async def cancel():
            task = asyncio.create_task(hug.call(use, code=42))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                task.cancel()
                await asyncio.sleep(0)
                self.assertFalse(task.done())
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(events, ["finished"])

        asyncio.run(cancel())

    def test_effect_scope(self):
        events = []

        @hug.effect(
            kind="read", default=lambda key_id: events.append(key_id) or "available"
        )
        def fetch(key_id: int) -> str:
            events.append(key_id)
            return "available"

        def lookup(key_id: int) -> str:
            return fetch(key_id)

        @hug.inject(result=lookup)
        @hug.effects(fetch, audit=events.append)
        def show(result: str) -> str:
            return result

        self.assertEqual(hug.call(show, key_id=42), "available")
        self.assertEqual(events.count(42), 1)
        self.assertEqual(
            [event["status"] for event in events if isinstance(event, dict)].count(
                "started"
            ),
            1,
        )


def article_lookup(article_id: int) -> Article:
    return Article(article_id)
