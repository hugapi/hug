"""Public projection, exact call counts and refusal vs. guarantee failure."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier
from typing import Annotated

from hug._projection import ProjectionError

import hug
from hug import _native, _worker
from test_runtime import HUG, api_request, server

SOURCE = """from pathlib import Path
import hug

Path("loaded").touch()

def _identity(result, number):
    with Path("checked").open("a") as log:
        print("checked", file=log)
    if number == 3:
        raise hug.InputError("number", "PRIVATE refusal")
    return result == number

@hug.ensure(_identity)
def save(number: int) -> int:
    with Path("called").open("a") as log:
        print("called", file=log)
    return 99887766 if number else number
"""


def plan(fn):
    return _worker._handler(
        fn, _worker.resolved_signature(fn), "ui", None, lambda v: v, local_form=True
    )


class Postconditions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.module = self.root / "file.py"
        self.module.write_text(SOURCE)

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        for value in ("PRIVATE", "99887766", "_identity"):
            self.assertNotIn(value, result.stdout + result.stderr)
        return result.stdout if not status else result.stderr

    def count(self, n):
        for path in ("called", "checked"):
            file = self.root / path
            self.assertEqual(
                len(file.read_text().splitlines()) if file.exists() else 0, n
            )

    def test_inspection_cli_and_redacted_failure(self):
        self.assertIn("postcondition", self.cli("inspect", "save", "--json"))
        self.assertFalse((self.root / "loaded").exists())
        self.cli("run", "save", "--help")
        self.cli("run", "save", "wrong", status=2)
        self.count(0)
        self.assertEqual(self.cli("run", "save", "0").strip(), "0")
        self.count(1)
        for n, reason in [(2, "failed"), (3, "could not be checked")]:
            issue = self.cli("run", "save", str(n), status=1)
            self.assertIn(f"{reason} after the handler returned", issue)
            self.assertIn("Check for saved changes", issue)
            self.count(n)

    def test_registered_runtime_diff_and_http(self):
        self.module.write_text(
            SOURCE.replace("@hug.ensure", '@hug.post("/save")\n@hug.ensure')
        )
        evidence = self.cli("inspect", "--runtime", "file.py", "--json")
        self.assertEqual(
            json.loads(evidence)["bindings"][0]["postconditions"],
            [["result", "number"]],
        )
        (self.root / "snapshot").write_text(evidence)
        report = json.loads(self.cli("diff", "--json", "snapshot", "snapshot"))
        self.assertIn("postcondition", [c["kind"] for c in report["changes"]])
        self.count(0)
        with server(self.root, "file.py", dev=True) as host:
            for n in (1, 3):
                status, body = api_request(host, "/save", json.dumps({"number": n}))
                self.assertEqual(status, 500, body)
                self.assertNotIn(b"99887766", body)
                self.assertNotIn(b"PRIVATE", body)
        self.count(2)

    def test_record_list_change_visible_alongside_guarantee(self):
        source = """from dataclasses import dataclass
from typing import Annotated
import hug

@dataclass
class Row:
    minutes: Annotated[int, hug.Range(ge=0)]

@hug.post("/save")
@hug.ensure(lambda result: result >= 0)
def save(rows: list[Row]) -> int:
    return len(rows)
"""
        for args in (("save",), ("--runtime", "file.py")):
            for name, value in [
                ("before", source),
                ("after", source.replace("ge=0", "ge=1")),
            ]:
                self.module.write_text(value)
                (self.root / name).write_text(self.cli("inspect", *args, "--json"))
            report = json.loads(self.cli("diff", "--json", "before", "after"))
            self.assertIn("row_shape", [c["kind"] for c in report["changes"]])

    def test_public_copy_positional_and_defaults(self):
        observed = []

        @dataclass
        class Part:
            name: str
            _secret: str

        def check(result, quantity, *, note):
            observed.append((result.copy(), quantity, note))
            result.clear()
            return True

        @hug.ensure(check)
        @hug.ensure(lambda result: result == {"name": "A"})
        def create(quantity: int, /, *, note: str = "default") -> Part:
            return Part("A", "PRIVATE")

        self.assertEqual(create(3)._secret, "PRIVATE")
        send = _native.desktop_form(plan(create)).submit
        send({"quantity": "4"}, validate_only=True)
        self.assertEqual(observed, [])
        self.assertEqual(
            send({"quantity": "4"}), {"status": "ok", "value": {"name": "A"}}
        )
        self.assertEqual(observed, [({"name": "A"}, 4, "default")])

    def test_no_retry_or_public_correction_after_handler(self):
        calls = []

        def check(result):
            calls.append("ensure")
            if result == 1:
                raise hug.InputError("number", "PRIVATE")
            if result == 2:
                raise hug.Busy()
            if result == 3:
                raise PermissionError("PRIVATE")
            if result == 4:
                return 1
            return False

        @hug.ensure(check)
        def apply(number: int) -> Annotated[int, hug.Range(ge=0)]:
            calls.append("handler")
            if number == 5:
                raise hug.InputError("number", "Enter a different value.")
            return number

        invoke, *_ = plan(apply)
        send = _native.desktop_form(plan(apply)).submit
        self.assertEqual(send({"number": "5"})["status"], "invalid")
        self.assertEqual(calls, ["handler"])
        calls.clear()
        self.assertEqual(send({"number": "-1"}), {"status": "failed"})
        self.assertEqual(calls, ["handler"])
        for number in range(5):
            calls.clear()
            self.assertEqual(send({"number": str(number)}), {"status": "failed"})
            self.assertEqual(calls, ["handler", "ensure"])
        with self.assertRaisesRegex(ProjectionError, "could not be checked"):
            invoke(None, number=4)

    def test_concurrent_checks_are_isolated(self):
        barrier = Barrier(4, timeout=10)

        def matches(number, result):
            barrier.wait()
            return result == [number]

        @hug.ensure(matches)
        def quote(number: int) -> list[int]:
            return [number if number % 2 == 0 else -1]

        send = _native.desktop_form(plan(quote)).submit
        with ThreadPoolExecutor(max_workers=4) as executor:
            jobs = [executor.submit(send, {"number": str(n)}) for n in range(4)]
            self.assertEqual(
                [job.result()["status"] for job in jobs],
                ["ok", "failed", "ok", "failed"],
            )

    def test_reject_unsafe_signatures_before_calls(self):
        async def async_check(result):
            return True

        with self.assertRaises(TypeError):
            hug.ensure(async_check)
        for predicate in (
            lambda n: True,
            lambda result, _actor: True,
            lambda result, api_key: True,
            lambda result, *args: True,
        ):
            with self.assertRaises(ValueError):
                hug.ensure(predicate)

        @hug.ensure(lambda result: True)
        def collision(result: int):
            raise AssertionError

        @hug.ensure(lambda result, tags: True)
        def mutable(tags: list[str]):
            raise AssertionError

        @hug.ensure(lambda result, missing: True)
        def absent(n: int):
            raise AssertionError

        for function in (collision, mutable, absent):
            with self.assertRaisesRegex(ValueError, "hug.ensure"):
                plan(function)

    def test_async_after_await(self):
        calls = []

        @hug.ensure(lambda result: result > 0)
        async def save(amount: int) -> int:
            calls.append(amount)
            return amount

        for value, expected in ((0, 500), (3, 200)):
            status, _, body = _worker.fixture_http(save, json.dumps({"amount": value}))
            self.assertEqual(status, expected, body)
        self.assertEqual(calls, [0, 3])
