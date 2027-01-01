"""hug-tasks with the core alone. hug-dev must pass the same tests."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import CancelledError
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

from hug_tasks import Queue, checkpoint, depends, every, submit, task, workflow
from hug_tasks.schedule import tick

import hug

ALONE = not find_spec("_hug_dev")
APP = """
import hug
from hug_tasks import task

@task()
def double(number: int) -> int:
    print("noise")
    return number * 2

@task()
@hug.action("delete", confirm="Delete it for good.")
def drop(number: int) -> int:
    return number

@task()
@hug.local
@hug.action("delete", confirm="Delete locally?")
def local_drop(number: int) -> int:
    return number

@task()
@hug.action("delete", confirm="Delete outside?")
@hug.local
def outer_drop(number: int) -> int:
    return number
"""


class Alone(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.queue = Queue(self.root / "private/jobs.sqlite3")

    def run_all(self, function, /, *args, **kwargs):
        future = self.queue.submit(function, *args, **kwargs)
        self.queue.drain()
        return future

    def test_the_rules_hold_in_a_worker(self):
        calls = []

        @task()
        @hug.require(lambda count: count != 13, field="count", message="Not thirteen.")
        @hug.ensure(lambda result: result != 40)
        def order(
            count: Annotated[int, hug.Range(ge=1, le=50)], day: date | None = None
        ) -> float:
            calls.append((count, day))
            return count

        self.assertEqual(self.run_all(order, 2, day="2027-01-02").result(), 2.0)
        self.assertEqual(calls, [(2, date(2027, 1, 2))])
        # The runner of hug-dev takes True for 1, as it does elsewhere.
        for count in (0, 13, "x", *([True] if ALONE else [])):
            self.assertEqual(self.run_all(order, count).status(), "failed")
        self.assertEqual(len(calls), 1)
        # It ran, and its result broke the promise.
        self.assertEqual(self.run_all(order, 40).status(), "failed")
        for wrong in ({}, {"count": 1, "other": 2}):
            with self.assertRaises(ValueError):
                self.queue.submit(order, **wrong)

    def test_a_graph_with_progress(self):
        @task()
        def first(number: int) -> int:
            hug.progress(0.5, "private")
            checkpoint({"at": 1})
            return number + 1

        @workflow()
        def whole(number: int) -> int:
            return submit(first, number).result(10) * 2

        @task()
        @depends(first)
        def after(number: int) -> int:
            return number

        future = self.queue.submit(first, 1)
        self.assertEqual(self.run_all(first, future).result(), 3)
        kinds = [event["kind"] for event in future.progress()]
        self.assertEqual(kinds, ["queued", "running", "progress", "done"])
        outer = self.queue.submit(whole, 4)
        self.queue.drain(workers=2)
        self.assertEqual(outer.result(), 10)
        with self.assertRaisesRegex(ValueError, "first"):
            self.queue.submit(after, 1)

    def test_cancel_and_retry(self):
        ran = []

        @task(repeatable=True, retries=1, backoff=0)
        def flaky() -> int:
            ran.append(1)
            if len(ran) == 1:
                raise RuntimeError("private")
            return len(ran)

        self.assertEqual(self.run_all(flaky).result(), 2)
        future = self.queue.submit(flaky)
        future.cancel()
        self.queue.drain()
        self.assertEqual(len(ran), 2)
        self.assertRaises(CancelledError, future.result)

    def test_a_timer(self):
        @every(60)
        @task()
        def poll() -> None: ...

        self.queue.register(poll)
        for minute, jobs in ((0, 0), (1, 1), (5, 1)):
            tick(self.queue, datetime(2027, 1, 1, 0, minute, tzinfo=UTC))
            self.assertEqual(len(self.queue.list()), jobs)

    def test_another_interface_can_offer_a_task(self):
        @task()
        def double(number: int) -> int:
            return number * 2

        self.assertEqual(double(2), 4)
        self.assertEqual(hug.local(double)(2), 4)
        self.assertEqual(hug.prepare(double).call({"number": "3"}, "text"), 6)

    def command(self, *words, **given):
        return subprocess.run(
            [sys.executable, "-I", "-m", "hug_tasks", *words],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
            **given,
        )

    def test_confirmation_cannot_be_abbreviated_or_hidden(self):
        (self.root / "app.py").write_text(APP, "utf-8")
        for name in ("drop", "local_drop", "outer_drop"):
            for extra in ([], ["--y"], ["--ye"], ["--enqueue"]):
                done = self.command("task", name, "1", *extra)
                self.assertNotEqual(done.returncode, 0, done)
                self.assertIn("--yes", done.stderr)
        self.assertEqual(json.loads(self.command("tasks").stdout), [])
        for name in ("local_drop", "outer_drop"):
            done = self.command("task", name, "1", "--yes")
            self.assertEqual((done.returncode, done.stdout), (0, "1\n"), done)

    def test_worker_refuses_new_confirmation(self):
        calls = []

        @task()
        @hug.local
        def clean(n: int) -> None:
            calls.append(n)

        job = self.queue.submit(clean, 7)
        hug.action("delete", confirm="Delete now?")(clean)
        self.queue.drain()
        self.assertEqual(job.status(), "incompatible")
        self.assertEqual(calls, [])

    def test_offsets_and_record_inputs(self):
        @dataclass
        class Item:
            sku: str

        @dataclass
        class Order:
            item: Item
            count: int = 1

        @task()
        def deliver(order: Order, when: datetime) -> str:
            return f"{order.item.sku} {order.count} {when.isoformat()}"

        stamp = "2027-01-01T09:30Z"
        record = {"item": {"sku": "tea"}}
        self.assertEqual(
            self.run_all(deliver, record, stamp).result(),
            "tea 1 2027-01-01T09:30:00+00:00",
        )

        @task()
        @hug.local
        def wrapped(order: Order, when: datetime) -> str:
            return deliver(order, when)

        self.assertEqual(
            self.run_all(wrapped, record, stamp).result(),
            "tea 1 2027-01-01T09:30:00+00:00",
        )
        for operation in (deliver, wrapped):
            for bad in (
                "tea",
                record | {"item.sku": "other"},
                record | {"extra": 1},
                {},
                {"item": "tea"},
            ):
                self.assertEqual(self.run_all(operation, bad, stamp).status(), "failed")
        if ALONE:
            with self.assertRaisesRegex(ValueError, "records"):
                self.queue.submit_inputs(deliver, ["tea", stamp])

    def test_record_refused_before_handler(self):
        calls = []

        @dataclass
        class Item:
            sku: Annotated[str, hug.Length(min=1, max=5)]

        @task()
        def take(item: Item) -> str:
            calls.append(item)
            return item.sku

        for bad in ("tea", "much too long", {"sku": "much too long"}):
            self.assertEqual(self.run_all(take, bad).status(), "failed")
        self.assertEqual(calls, [])

    def test_unsupported_record_shapes_never_reach_the_handler(self):
        from hug_tasks._calls import invoke

        @dataclass
        class Item:
            sku: Annotated[str, hug.Length(min=1, max=5)]

        calls = []

        def operation(hint, name):
            @task(name=name)
            def take(value: hint) -> str:
                calls.append(value)
                return "called"

            return take

        @dataclass
        class Upload:
            data: Annotated[bytes, hug.File(max_bytes=4)]

        @task()
        def many(*items: Item) -> str:
            calls.append(items)
            return "called"

        with self.assertRaises(ValueError):
            self.queue.submit(many, "tea")
        with self.assertRaises((TypeError, ValueError)):
            invoke(many, "tea")

        bad = {"sku": "too long"}
        for index, (hint, value) in enumerate(
            (
                (Upload, {"data": 10}),
                (Item | None, "tea"),
                (list[Item], [bad]),
                (tuple[Item, ...], [bad]),
                (dict[str, Item], {"item": bad}),
                (list[dict[str, Item]], [{"item": {"sku": "tea"}}]),
            )
        ):
            with self.subTest(hint=hint):
                take = operation(hint, f"take{index}")
                with self.assertRaises(ValueError):
                    self.queue.submit(take, value)
                with self.assertRaises((TypeError, ValueError)):
                    invoke(take, value)
        self.assertEqual(calls, [])
        self.assertEqual(self.queue.list(), [])

    @unittest.skipUnless(sys.version_info >= (3, 12), "needs PEP 695 aliases")
    def test_aliases_cannot_hide_records_or_uploads(self):
        from typing import Generic, TypeAliasType, TypeVar

        from hug_tasks._calls import invoke

        @dataclass
        class Item:
            sku: Annotated[str, hug.Length(min=1, max=5)]

        T = TypeVar("T")

        @dataclass
        class Parcel(Generic[T]):
            sku: Annotated[str, hug.Length(min=1, max=5)]
            extra: T | None = None

        single = TypeAliasType("Single", Item)
        items = TypeAliasType("Items", list[Item])
        upload = TypeAliasType("Upload", Annotated[bytes, hug.File(max_bytes=4)])
        calls = []
        for index, (hint, value) in enumerate(
            (
                (Parcel[str], "too long"),
                (list[Parcel[str]], ["too long"]),
                (TypeAliasType("Specialized", Parcel[str]), "too long"),
                (single, "too long"),
                (items, ["too long"]),
                (list[single], ["too long"]),
                (upload, 6),
                (TypeAliasType("Files", list[upload]), [6]),
            )
        ):
            with self.subTest(hint=hint):

                @task(name=f"alias{index}")
                def take(value: hint) -> str:
                    calls.append(value)
                    return "called"

                with self.assertRaises(ValueError):
                    self.queue.submit(take, value)
                with self.assertRaises((TypeError, ValueError)):
                    invoke(take, value)
        self.assertEqual(calls, [])
        self.assertEqual(self.queue.list(), [])

        number = TypeAliasType("Number", int)

        @task()
        def double(value: number) -> int:
            return value * 2

        self.assertEqual(self.run_all(double, "21").result(), 42)

    def test_local_words_survive_storage(self):
        @task()
        @hug.local
        def collect(day: date, at: time, path: Path, number: float) -> str:
            return f"{day.isoformat()} {at.isoformat()} {path.name} {number}"

        words = ["2027-01-02", "10:25", "tea.txt", "inf"]
        future = self.queue.submit_inputs(collect, words)
        self.queue.drain()
        self.assertEqual(future.result(), "2027-01-02 10:25:00 tea.txt inf")
        self.assertEqual(self.run_all(collect, *words).result(), future.result())

    def test_file_is_refused_before_enqueue(self):
        @task()
        def upload(data: Annotated[bytes, hug.File(max_bytes=4)]) -> int:
            return len(data)

        from hug_tasks._calls import invoke

        for value in ("file", 10, [65] * 5):
            with self.assertRaisesRegex(ValueError, "JSON"):
                self.queue.submit(upload, value)
            with self.assertRaisesRegex(TypeError, "JSON"):
                invoke(upload, value)
        self.assertEqual(self.queue.list(), [])

    def test_the_command_line(self):
        (self.root / "app.py").write_text(APP, "utf-8")
        done = self.command("task", "double", "21")
        self.assertEqual((done.returncode, done.stdout.split()), (0, ["noise", "42"]))
        queued = self.command("task", "double", "4", "--enqueue").stdout.strip()
        self.assertEqual(self.command("worker", "app.py", "--once").returncode, 0)
        jobs = json.loads(self.command("tasks").stdout)
        self.assertEqual([job["state"] for job in jobs], ["done", "done"])
        self.assertEqual(jobs[1]["id"], queued)
        for words, text in (
            (("task", "nothing"), "Choose a task"),
            (("task", "double"), "Invalid arguments for double"),
            (("task", "drop", "1"), "Delete it for good. Add --yes to confirm."),
            (("tasks", "inspect", "x"), "Unknown task ID"),
        ):
            done = self.command(*words)
            self.assertEqual(done.returncode, 1, done)
            self.assertIn(text, done.stderr)
        self.assertEqual(len(json.loads(self.command("tasks").stdout)), 2)
        done = self.command("task", "drop", "1", "--yes")
        self.assertEqual((done.returncode, done.stdout), (0, "1\n"))
        self.assertEqual(self.command().returncode, 2)

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a terminal")
    def test_a_person_is_asked_before_it_is_queued(self):
        (self.root / "app.py").write_text(APP, "utf-8")
        for answer, code, jobs in ((b"n\n", 1, 0), (b"y\n", 0, 1)):
            parent, child = os.openpty()
            try:
                os.write(parent, answer)
                done = subprocess.run(
                    [sys.executable, "-I", "-m", "hug_tasks", "task", "drop", "1"],
                    cwd=self.root,
                    stdin=child,
                    capture_output=True,
                    text=True,
                    check=False,
                )
            finally:
                os.close(parent)
                os.close(child)
            self.assertEqual(done.returncode, code, done.stderr)
            self.assertIn("Delete it for good. Continue? [y/N]", done.stderr)
            self.assertEqual(len(json.loads(self.command("tasks").stdout)), jobs)

    @unittest.skipUnless(ALONE, "hug-dev has these")
    def test_what_needs_hug_dev(self):
        async def later() -> None: ...

        with self.assertRaisesRegex(ValueError, "synchronous"):
            self.queue.submit(task()(later))
        (self.root / "app.py").write_text("def a() -> int: return 1\n", "utf-8")
        for words, text in (
            (("task", "a"), "Mark a function"),
            (("task", "@plan"), "hug[dev]"),
            (("tasks", "--service", "x"), "hug[dev]"),
        ):
            done = self.command(*words)
            self.assertEqual(done.returncode, 1, done)
            self.assertIn(text, done.stderr)

    @unittest.skipUnless(ALONE, "hug-dev loads more")
    def test_it_brings_no_interface(self):
        source = (
            "import sys, hug_tasks\n"
            "import hug\n"
            "print(hug._dev, sorted(m for m in sys.modules if m.startswith('_hug_')\n"
            "    and '.' in m and not m.endswith('.public')))"
        )
        done = subprocess.run(
            [sys.executable, "-I", "-c", source],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(done.stdout, "None []\n")


if __name__ == "__main__":
    unittest.main()
