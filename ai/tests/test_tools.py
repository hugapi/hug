from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Annotated
from unittest import TestCase

from hug_ai import Failure, Limit, Script, Session, Tool
from pydantic import Field


def yes(*args, **kwargs):
    return True


class Tools(TestCase):
    def setUp(self):
        self.events = []

        def add(count: int = 1) -> int:
            """Add boards."""
            self.events.append(count)
            return count

        self.tool = Tool(add, allow=lambda count: 0 < count < 10)
        self.session = Session(Script(), "demo", call_ceiling=0)

    def test_hidden_arguments_cannot_be_registered(self):
        for field in (Field(exclude=True), Field(exclude_if=lambda n: n > 0)):

            def pay(cents: Annotated[int, field]) -> int:
                self.events.append(cents)
                return cents

            with self.assertRaisesRegex(TypeError, "cents"):
                Tool(pay, allow=yes)
        self.assertFalse(self.events)

    def test_preview(self):
        info = self.tool.describe()
        self.assertEqual(info["description"], "Add boards.")
        self.assertEqual(info["inputSchema"]["properties"]["count"]["type"], "integer")
        self.assertEqual(info["outputSchema"]["type"], "integer")
        self.tool.propose(self.session, "{}")
        for bad in (
            '{"count":1,"count":2}',
            '{"count":NaN}',
            '{"count":true}',
            '{"_actor":"admin"}',
            '{"count":"2"}',
            '{"extra":1}',
        ):
            with self.assertRaises(Failure):
                self.tool.propose(self.session, bad)
        self.assertFalse(self.events)

    def test_denied_and_stale(self):
        for data, review in [
            ('{"count":10}', yes),
            ("{}", lambda *_: False),
            ("{}", lambda *_: "yes"),
        ]:
            perform = self.tool.propose(self.session, data)
            with self.assertRaises(PermissionError):
                perform(review)
            with self.assertRaises(Failure):
                perform(yes)
        self.assertFalse(self.events)

    def test_once(self):
        action = self.tool.propose(self.session, "{}")
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(action, yes) for _ in range(2)]
        self.assertEqual(sum(isinstance(f.exception(), Failure) for f in futures), 1)
        self.assertEqual(self.events, [1])

    def test_limit(self):
        self.session.steps = 0
        with self.assertRaises(Limit):
            self.tool.propose(self.session, "{}")(yes)
        self.assertFalse(self.events)

    def test_bad_result(self):
        def incorrect() -> int:
            return "5"

        def private(_actor: str) -> str:
            return _actor

        with self.assertRaises(TypeError):
            Tool(private, allow=yes)
        with self.assertRaises(Failure):
            Tool(incorrect, allow=yes).propose(self.session, "{}")(yes)

    def test_review_failure(self):
        def unavailable(*args):
            raise RuntimeError("private")

        action = self.tool.propose(self.session, "{}")
        with self.assertRaisesRegex(Failure, "before execution"):
            action(unavailable)
        self.assertEqual(self.events, [])

    def test_dataclass_result(self):
        @dataclass
        class Receipt:
            total: int

        def quote(quantity: int) -> Receipt:
            return Receipt(5 if quantity else "invalid")

        tool = Tool(quote, allow=yes)
        self.assertEqual(tool.propose(self.session, '{"quantity":1}')(yes), Receipt(5))
        with self.assertRaises(Failure):
            tool.propose(self.session, '{"quantity":0}')(yes)
