"""Approved async calls in a local object session and their ordinary Python export."""

import asyncio
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._objects import CallFailed, IncompleteSource, ObjectSession, OneTimeRequired
from hug._workspace import Workspace

from hug import _installed


class AsyncWorkspaceTests(unittest.TestCase):
    def test_stdlib_iterator_through_async_function_and_method(self):
        worker = Workspace()
        self.addCleanup(worker.close)

        def run(**message):
            reply = worker.request(dict(approval="once", **message))
            self.assertTrue(reply["ok"], reply)
            return reply["result"]

        start = run(
            op="call", module="itertools", name="count", args=[8], label="start"
        )
        stream = run(
            op="call",
            module="asyncio",
            name="sleep",
            args=[0],
            kwargs={"result": {"$ref": start["token"]}},
            label="stream",
        )
        queue = run(op="call", module="asyncio", name="Queue", label="queue")
        run(
            op="invoke",
            token=queue["token"],
            name="put_nowait",
            args=[{"$ref": stream["token"]}],
        )
        received = run(op="invoke", token=queue["token"], name="get", label="received")
        self.assertEqual(received["preview"]["kind"], "iterator")

        page = {"op": "take", "token": received["token"], "limit": 2, "label": "page"}
        self.assertFalse(worker.request(page)["ok"])
        self.assertFalse(worker.request(dict(page, approval="once", limit=51))["ok"])
        self.assertEqual(run(**page)["preview"]["rows"], [["0", "8"], ["1", "9"]])
        self.assertEqual(
            run(op="take", token=start["token"], limit=1, label="tail")["preview"][
                "rows"
            ],
            [["0", "10"]],
        )
        source = worker.request({"op": "source"})["source"]
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                source
                + """
assert start is stream is received
assert page == [8, 9] and tail == [10] and next(start) == 11
assert queue.empty()
""",
            ],
            check=True,
            timeout=10,
        )


class AsyncObjectTests(unittest.TestCase):
    def setUp(self):
        self.session = ObjectSession()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.addCleanup(sys.modules.pop, "tallyfixture", None)
        self.root = root
        (root / "tallyfixture.py").write_text("""
import asyncio
from collections import Counter

async def tally(items):
    await asyncio.sleep(0)
    return Tally(items)

class Tally(Counter):
    async def add(self, item):
        await asyncio.sleep(0)
        self[item] += 1
        return self

    async def save(self):
        self.clear()

    async def fail(self, cancel):
        self.clear()
        if cancel:
            raise asyncio.CancelledError("private detail")
        raise ValueError("private detail")

    async def rows(self):
        yield self.popitem()

    async def pending(self):
        return Deferred()

    def borrowed(self):
        self.job = self.add("unexpected")
        return self.job

    async def stream(self):
        return self.rows()

class Deferred:
    def __getattribute__(self, name):
        raise AssertionError("lookup")
    def __await__(self):
        raise AssertionError("unapproved await")
""")

    def test_async_factory_mutation_and_fresh_replay(self):
        s = self.session
        with self.assertRaises(PermissionError):
            s.call("tallyfixture", "tally", ["aba"], {})
        self.assertNotIn("tallyfixture", sys.modules)
        h = s.call(
            "tallyfixture", "tally", ["aba"], {}, approval="once", label="asyncio"
        )
        with self.assertRaises(PermissionError):
            s.invoke(h, "add", ["b"], {})
        alias = s.invoke(h, "add", ["b"], {}, approval="session", label="updated")
        self.assertIs(s.value(alias), s.value(h))
        s.invoke(h, "add", ["b"], {})
        s.revoke()
        with self.assertRaises(PermissionError):
            s.invoke(h, "add", ["b"], {})
        self.assertEqual(s.value(h), {"a": 2, "b": 3})
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                f"import sys\nsys.path.insert(0, {str(self.root)!r})\n"
                + s.source()
                + "assert updated is asyncio and updated == {'a': 2, 'b': 3}",
            ],
            check=True,
            timeout=10,
        )
        with self.assertRaises(OneTimeRequired):
            s.invoke(h, "save", [], {}, approval="session")
        saved = s.invoke(h, "save", [], {}, approval="once")
        self.assertIsNone(s.value(saved))
        self.assertEqual(s.value(h), {})
        source = s.source()
        self.assertLess(
            source.index("raise _builtins.SystemExit"), source.index("asyncio.save()")
        )

    def test_failed_mutation_and_cancellation_are_not_replayed(self):
        s = self.session
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                s.reset()
                h = s.call("tallyfixture", "tally", ["a"], {}, approval="once")
                with self.assertRaisesRegex(CallFailed, "may have changed") as failure:
                    s.invoke(h, "fail", [cancel], {}, approval="session")
                self.assertNotIn("private detail", str(failure.exception))
                self.assertEqual(s.value(h), {})
                with self.assertRaises(PermissionError):
                    s.invoke(h, "fail", [cancel], {})
                with self.assertRaises(IncompleteSource):
                    s.source()
                self.assertNotIn(".fail(", s.source(prefix=True))

    def test_unsupported_results_give_guidance_without_running_hooks(self):
        s = self.session
        h = s.call("tallyfixture", "tally", ["a"], {}, approval="once")
        with self.assertRaisesRegex(CallFailed, "bounded page"):
            s.invoke(h, "rows", [], {}, approval="once")
        self.assertEqual(len(s.history()), 1)
        with self.assertRaisesRegex(CallFailed, "bounded page"):
            s.invoke(h, "stream", [], {}, approval="once")
        self.assertEqual(s.value(h), {"a": 1})
        with self.assertRaisesRegex(CallFailed, "awaitable"):
            s.invoke(h, "pending", [], {}, approval="once")
        with self.assertRaises(IncompleteSource):
            s.source()

    def test_sync_method_cannot_implicitly_run_or_close_a_borrowed_coroutine(self):
        s = self.session
        h = s.call("tallyfixture", "tally", ["a"], {}, approval="once")
        with self.assertRaisesRegex(CallFailed, "awaitable"):
            s.invoke(h, "borrowed", [], {}, approval="once")
        tally = s.value(h)
        self.addCleanup(tally.job.close)
        self.assertEqual(tally, {"a": 1})
        self.assertIs(asyncio.run(tally.job), tally)

    def test_no_nested_loop(self):
        async def attempt():
            with self.assertRaisesRegex(CallFailed, "active event loop"):
                self.session.call("asyncio", "sleep", [0], {}, approval="once")

        asyncio.run(attempt())
        self.assertEqual(self.session.history(), [])
