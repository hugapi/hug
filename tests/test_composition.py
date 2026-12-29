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
        self.assertEqual(before, (inspect.signature(comments), comments.__annotations__, comments.__doc__))
        article = Article(42)
        self.assertEqual(comments(article), ["42"])
        with self.assertRaises(TypeError):
            comments(article_id=42)
        managed = hug.local()(comments)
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

        @hug.inject(origin=hug.bind(location, prefix="from_"),
                    destination=hug.bind(location, prefix="to_"))
        @hug.local()
        def journey(origin: str, destination: str) -> str:
            return origin + destination

        self.assertIn("errors", journey(from_code="1", to_code="?"))
        self.assertEqual(calls, [])
        self.assertEqual(journey(from_code="1", to_code="2", to_country="CA"), "1US2CA")
        self.assertEqual(calls, [1, 2])

    def test_provider_and_spoofing(self):
        mod = ModuleType("composition_fixture")
        with patch.dict(sys.modules, {mod.__name__: mod}):
            exec("""import hug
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
@hug.local()
def comments(article: str) -> str:
    return article
""", vars(mod))
            with self.assertRaises(PermissionError):
                mod.comments(article="spoof")
            with hug.TestClient(mod) as client:
                for extra in ({"article": "spoof"}, {"_actor": "spoof"}):
                    self.assertEqual(client.post("/comments", json={"article_id": 2, **extra}).status_code, 400)
                self.assertEqual(client.post("/comments", json={"article_id": 2}).status_code, 403)
                self.assertEqual(mod.events, [])
                self.assertEqual(client.post("/comments", json={"article_id": 2}, headers={"Authorization": "allowed"}).json(), "2")
                self.assertEqual(mod.events, ["trusted"])
