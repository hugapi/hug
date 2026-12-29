import asyncio
import json
from contextlib import aclosing
from dataclasses import dataclass
from unittest import IsolatedAsyncioTestCase

import httpx
from hug_ai import Chat, Failure, Limit, Script, Session


@dataclass
class Count:
    quantity: int


def run(provider, **options):
    return Session(provider, "demo", call_ceiling=0, **options)


class Requests(IsolatedAsyncioTestCase):
    async def test_structured(self):
        self.assertEqual(
            await run(Script(['{"quantity":', "1}"])).ask("Count", Count), Count(1)
        )
        for bad in [
            '{"quantity":"1"}',
            "{}",
            '{"quantity":1,"actor":2}',
            "not json",
            "",
        ]:
            with self.assertRaises(Failure):
                await run(Script([bad])).ask("Count", Count)

    async def test_limits(self):
        s = Session(Script(["too long"]), "demo", call_ceiling=3, budget=5, max_bytes=4)
        with self.assertRaises(Limit):
            await s.text("long prompt")
        self.assertEqual(s.remaining, 5)
        with self.assertRaises(Limit):
            await s.text("hey")
        self.assertEqual(s.remaining, 2)
        with self.assertRaises(Limit):
            await s.text("hey")
        for options in ({"steps": 0}, {"calls": 0}):
            with self.assertRaises(Limit):
                await run(Script(["no"]), **options).text("hi")
        with self.assertRaises(ValueError):
            run(Script(), calls=-1)

    async def test_cancel_and_deadline(self):
        started = asyncio.Event()
        closed = asyncio.Event()

        async def wait(*args):
            try:
                started.set()
                await asyncio.Event().wait()
                yield "done"
            finally:
                closed.set()

        s = run(wait)
        task = asyncio.create_task(s.text("hello"))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(closed.is_set())
        self.assertEqual(s.history, ["request", "cancelled"])
        with self.assertRaisesRegex(Failure, "deadline"):
            await run(wait, timeout=0.01).text("hi")

    async def test_stream_close(self):
        s = run(Script(["one", "two"]))
        async with aclosing(s.stream("x")) as stream:
            self.assertEqual(await anext(stream), "one")
        self.assertEqual(s.history[-1], "cancelled")

    async def test_failure_redaction(self):
        async def broken(*args):
            raise RuntimeError("private")
            yield

        s = run(broken)
        with self.assertRaises(Failure) as error:
            await s.text("private")
        self.assertNotIn("private", str(error.exception) + str(s.history))

    async def test_endpoint(self):
        for url in [
            "https://example.org",
            "http://example.org",
            "http://127.0.0.1/?q=1",
        ]:
            with self.assertRaises(ValueError):
                Chat(url)
        with self.assertRaises(ValueError):
            Chat("http://example.org", hosted=True)

    async def test_transport(self):
        seen = []

        def respond(request):
            seen.append(json.loads(request.content))
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=b': comment\r\ndata: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n',
            )

        for url, hosted in [
            ("http://127.0.0.1/chat", False),
            ("https://example.org/chat", True),
        ]:
            s = run(
                Chat(url, hosted=hosted, transport=httpx.MockTransport(respond)),
                max_tokens=7,
            )
            self.assertEqual(await s.text("hello"), "ok")
            self.assertEqual(
                seen[-1],
                {
                    "model": "demo",
                    "messages": [{"role": "user", "content": "hello"}],
                    "max_tokens": 7,
                    "stream": True,
                },
            )

    async def test_truncated_invalid_redirect_and_failure(self):
        def transport(status, data):
            return httpx.MockTransport(
                lambda request: httpx.Response(
                    status,
                    headers={
                        "Content-Type": "text/event-stream",
                        "Location": "https://example.org",
                    },
                    content=data,
                )
            )

        for status, data in [
            (200, b'data: {"choices":[{"delta":{"content":"x"}}]}\n'),
            (200, b"data: nonsense\n"),
            (307, b""),
            (503, b""),
        ]:
            s = run(Chat("http://127.0.0.1", transport=transport(status, data)))
            with self.assertRaises(Failure):
                await s.text("hi")
            self.assertEqual(s.calls, 1)
