"""The core can plan files, streams and supplied values without loading an adapter."""

import json
import unittest
from collections.abc import AsyncIterator, Iterator
from enum import Enum
from importlib.util import find_spec
from typing import Annotated

import hug


def upload(data: Annotated[bytes, hug.File(max_bytes=3, accept="text/plain")]):
    return len(data)


class Declarations(unittest.TestCase):
    def test_file(self):
        plan = hug.prepare(upload)
        (item,) = plan.description["inputs"]
        self.assertEqual(
            (item["kind"], item["max_bytes"], item["accept"]), ("file", 3, "text/plain")
        )
        self.assertEqual(hug.local(upload)(b"abc"), 3)
        for value in (b"abcd", "abc", 1, None):
            with self.assertRaises(hug.InputError):
                plan.call({"data": value})
        for source in ("text", "json"):
            with self.assertRaises(hug.InputError):
                plan.call({"data": b"a"}, source)
        for size in (0, True, 49153):
            with self.assertRaises(ValueError):
                hug.File(max_bytes=size)

    def test_supplied(self):
        calls = []

        @hug.provider()
        def member():
            calls.append("provide")
            return "Ada"

        @hug.action("change", confirm="Save?")
        def save(count: int, *, _member):
            calls.append("save")
            return _member, count

        suppliers = {"_member": member}
        plan = hug.prepare(save, provide=suppliers)
        self.assertNotIn("_member", json.dumps(hug.describe(save, provide=suppliers)))
        suppliers.clear()
        with self.assertRaises(hug.NotConfirmed):
            plan.call({"count": 1})
        for values in ({"count": "wrong"}, {"count": 1, "_member": "other"}):
            with self.assertRaises(hug.InputError):
                plan.call(values, confirmed=True)
        self.assertEqual(calls, [])
        self.assertEqual(plan.call({"count": 2}, confirmed=True), ("Ada", 2))
        self.assertEqual(calls, ["provide", "save"])
        with self.assertRaises(TypeError):
            hug.prepare(save)
        hug.action("change", confirm="Again?")(member)
        with self.assertRaises(TypeError):
            plan.call({"count": 2}, confirmed=True)
        self.assertEqual(calls, ["provide", "save"])

    def test_bad_provider(self):
        def read(_actor):
            return _actor

        @hug.provider(scope="application")
        def startup():
            self.fail()

        async def later():
            self.fail()

        for provider in (
            startup,
            later,
            lambda request: None,
            lambda *args: None,
            lambda **kwargs: None,
        ):
            with self.assertRaises(TypeError):
                hug.prepare(read, provide={"_actor": provider})

        def actor():
            raise PermissionError

        with self.assertRaises(PermissionError):
            hug.prepare(read, provide={"_actor": actor}).call({})

    def test_invalid_streams_are_refused_without_reading(self):
        class Numeric(Enum):
            ONE = 1

        for item in (
            hug.ServerSentEvent,
            hug.ServerSentEvent[bytes],
            object,
            Numeric,
            Annotated[int, object()],
        ):

            def bad() -> Iterator[item]:
                self.fail()
                yield None

            with self.subTest(item=item), self.assertRaises(TypeError):
                hug.describe(bad)

        def bounded(n: Annotated[int, hug.Range(ge=1)] = 0) -> Iterator[int]:
            yield n

        def number(n: float = float("nan")) -> Iterator[float]:
            yield n

        @hug.ensure(lambda result: True)
        def promised() -> Iterator[int]:
            yield 1

        for function in (bounded, number, promised):
            with self.subTest(function=function), self.assertRaises(ValueError):
                hug.describe(function)

    def test_stream(self):
        def events(n: int) -> Iterator[hug.ServerSentEvent[str]]:
            self.fail("discovery ran a reader")
            yield hug.ServerSentEvent("done")

        async def chunks() -> AsyncIterator[bytes]:
            self.fail()
            yield b"a"

        def wrong() -> AsyncIterator[int]:
            yield 1

        for fn, event, item in (
            (events, True, {"type": "string"}),
            (chunks, False, {"type": "string", "format": "binary"}),
        ):
            about = hug.describe(fn)
            self.assertEqual(
                about["result"], {"kind": "stream", "event": event, "items": item}
            )
            json.dumps(about)
            with self.assertRaises(TypeError):
                hug.prepare(fn)
        with self.assertRaises(TypeError):
            hug.describe(wrong)

    @unittest.skipUnless(find_spec("_hug_dev"), "needs hug-dev")
    def test_identity(self):
        from hug._streams import ServerSentEvent

        self.assertIs(ServerSentEvent, hug.ServerSentEvent)


if __name__ == "__main__":
    unittest.main()
