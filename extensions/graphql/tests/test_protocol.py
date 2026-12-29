import asyncio
import socket
import sys
import threading
import time
import unittest
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from types import ModuleType

import httpx
import uvicorn
from hug_graphql import Batch, schema
from hug_graphql.server import Endpoint

import hug

closed = threading.Event()
released = threading.Event()
loads = []


def member(request):
    if request.authorization not in ("alice", "bob"):
        raise PermissionError("hidden denial")
    return request.authorization


@dataclass
class Product:
    number: int
    _secret: str = "private"


@hug.graphql.query(provide={"_actor": member})
def products(_actor) -> list[Product]:
    return [Product(i) for i in range(100)]


async def fetch(keys):
    loads.append(keys)
    return {k: k + 1 for k in keys}


reviews = Batch(fetch)


@hug.graphql.field(Product, provide={"_actor": member})
async def rating(product: Product, _actor) -> int:
    return await reviews(product.number)


@hug.graphql.query(provide={"_actor": member})
def hello(name: str, _actor) -> str:
    return name + _actor


@hug.provider(scope="request")
@asynccontextmanager
async def subscriber(request):
    try:
        yield member(request)
    finally:
        released.set()


@hug.graphql.subscription(provide={"_actor": subscriber})
async def changes(_actor) -> AsyncIterator[str]:
    try:
        yield _actor
        await asyncio.Event().wait()
    finally:
        closed.set()


@hug.graphql.mutation()
def update(product: Product) -> int:
    return product.number


class Loopback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
        cls.url = "http://" + host + "/graphql"
        cls.app = Endpoint(schema(sys.modules[__name__]))
        cls.server = uvicorn.Server(
            uvicorn.Config(cls.app, lifespan="off", log_level="error")
        )
        thread = threading.Thread(
            target=cls.server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(setattr, cls.server, "should_exit", True)
        for i in range(100):
            if cls.server.started:
                return
            time.sleep(0.02)
        raise RuntimeError("Server failed")

    def test_batch(self):
        loads.clear()
        for user in ("alice", "bob"):
            r = httpx.post(
                self.url,
                headers={"authorization": user},
                json={
                    "query": "{products{...F}} fragment F on Product {rating again:rating}"
                },
            )
            self.assertEqual(
                r.json(),
                {
                    "data": {
                        "products": [
                            {"rating": i + 1, "again": i + 1} for i in range(100)
                        ]
                    }
                },
            )
        self.assertEqual(loads, [list(range(100))] * 2)

    def test_cancel(self):
        closed.clear()
        released.clear()
        with httpx.stream(
            "POST",
            self.url,
            headers={"authorization": "alice", "accept": "text/event-stream"},
            json={"query": "subscription {changes}"},
        ) as response:
            lines = response.iter_lines()
            self.assertEqual(next(lines), "event: next")
            self.assertEqual(next(lines), 'data: {"data":{"changes":"alice"}}')
        self.assertTrue(closed.wait(2))
        self.assertTrue(released.wait(2))

    def test_client(self):
        interface = ModuleType("contract")
        exec('__all__=["hello"]\ndef hello(name:str)->str: ...', vars(interface))  # noqa: S102 - literal contract fixture
        client = hug.use.GraphQL(
            self.url, interface=interface, headers={"authorization": "alice"}
        )
        self.assertEqual(client.hello("hi"), "hialice")
        self.assertIn("hello", dir(client))
        with self.assertRaises(TypeError):
            client.hello(5)

    def test_stub_and_error(self):
        import tempfile
        from pathlib import Path

        from hug_graphql.client import GraphQLError

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.pyi"
            path.write_text(
                "from typing import TypedDict\nclass Item(TypedDict):\n    number: int\ndef products() -> list[Item]: ..."
            )
            client = hug.use.GraphQL(
                self.url,
                interface=path,
                headers={"authorization": "bob"},
                version=self.app.version,
            )
            self.assertEqual(client.products(), [{"number": i} for i in range(100)])
            with self.assertRaises(GraphQLError) as caught:
                hug.use.GraphQL(self.url, interface=path).products()
            self.assertNotIn("hidden", str(caught.exception.errors))
            with self.assertRaises(httpx.HTTPStatusError):
                hug.use.GraphQL(self.url, interface=path, version="old").products()

    def test_no_mutation_retry(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "change.pyi"
            path.write_text("def edit(value:int)->int: ...")
            client = hug.use.GraphQL(self.url, interface=path, mutations={"edit"})
            with (
                patch.object(
                    httpx, "stream", side_effect=httpx.ReadTimeout("unknown outcome")
                ) as send,
                self.assertRaises(httpx.ReadTimeout),
            ):
                client.edit(7)
            send.assert_called_once()
            self.assertTrue(
                send.call_args.kwargs["json"]["query"].startswith("mutation")
            )
            self.assertFalse(send.call_args.kwargs["follow_redirects"])

    def test_typed_input_and_client_settings(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "contract.pyi"
            path.write_text(
                "from typing import TypedDict\nclass Product(TypedDict):\n    number:int\ndef update(product:Product)->int: ..."
            )
            for options in ({"mutations": {"typo"}}, {"timeout": 0}, {"timeout": 301}):
                with self.assertRaises(ValueError):
                    hug.use.GraphQL(self.url, interface=path, **options)
            with self.assertRaises(ValueError):
                hug.use.GraphQL("http://person@example.org", interface=path)
            client = hug.use.GraphQL(self.url, interface=path, mutations={"update"})
            self.assertEqual(client.update({"number": 8}), 8)
        self.assertEqual(asyncio.run(rating(Product(4), "alice")), 5)
