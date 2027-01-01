"""A check allows a call by returning True. Every other answer refuses it."""

import asyncio
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from importlib.util import find_spec

import hug


def offer(function):
    """List a function as an MCP tool, or say what the list would refuse."""
    if find_spec("mcp") is None:
        from hug._registry import protected

        if protected(function):
            raise ValueError("cannot preserve binding policy")
        return []
    app = hug.MCP("tools")
    app.tool()(function)

    async def tools():
        async with hug.MCPClient(app) as client:
            return await client.list_tools()

    return asyncio.run(tools())


def run(group, *words):
    """The exit status of a group that runs itself."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        try:
            return group.main([*words]) or 0
        except SystemExit as stop:
            return stop.code or 0


class StrictChecks(unittest.TestCase):
    def reached(self, answer):
        """The interfaces whose function ran."""
        ran = []

        def check():
            return answer

        group = hug.Group(requires=check)

        @group.cli()
        @group.get("/shown")
        def shown(*, by: str = "") -> str:
            ran.append(by)
            return by

        with hug.TestClient(group) as client:
            self.assertEqual(
                client.get("/shown", params={"by": "http"}).status_code,
                200 if answer is True else 403,
            )
        result = hug.CliRunner(group).invoke(["shown", "--by=runner"])
        self.assertEqual(result.exit_code == 0, answer is True, result.stderr)
        self.assertEqual(run(group, "shown", "--by=main") == 0, answer is True)
        return ran

    def test_every_interface(self):
        self.assertEqual(self.reached(True), ["http", "runner", "main"])
        for answer in (None, False, 1, "yes", "denied", object()):
            with self.subTest(answer=answer):
                self.assertEqual(self.reached(answer), [])

    def test_a_check_of_one_command(self):
        """Another command does not ask it, on both runners. All else does.

        panel= selects the runner of hug-dev.
        """
        for setting in ({}, {"panel": "Admin"}):
            with self.subTest(setting=setting):

                def show() -> str:
                    return "ok"

                group, other = hug.Group(), hug.Group()
                group.cli("public", **setting)(show)
                group.cli("admin", requires=lambda: False, **setting)(show)
                other.get("/open")(show)
                for name, status in (("public", 0), ("admin", 1)):
                    self.assertEqual(run(group, name), status)
                    result = hug.CliRunner(group).invoke([name])
                    self.assertEqual(result.exit_code, status)
                with hug.TestClient(other) as client:
                    self.assertEqual(client.get("/open").status_code, 403)
                self.assertRaises(PermissionError, hug.managed()(show))
                self.assertRaises(PermissionError, hug.call, show)
                # An interface without that entry cannot offer a guarded function.
                self.assertRaisesRegex(ValueError, "binding policy", offer, show)

    def test_entries_show_every_check(self):
        outer, inner = hug.Group(requires=lambda: True), hug.Group("inner")
        outer.include(inner)

        def check():
            return False

        def read() -> str:
            return "read"

        def added() -> str:
            return "added"

        inner.get("/read", requires=check)(read)
        inner.add("other", "added", added)
        (entry,) = outer.entries("http")
        self.assertEqual(len(entry.requires), 2)
        self.assertRaises(PermissionError, entry.permit)
        # Filled later, with another interface, in a group of a guarded one.
        self.assertRaisesRegex(ValueError, "binding policy", offer, added)

    def test_both_runners_call_a_check_alike(self):
        """One that names what hug-dev hands out gets it, however it starts."""
        for check, status in (
            (lambda: True, 0),
            (lambda answer=True: answer, 0),
            (lambda context=None: context is not None, 0),
            (lambda context=None: context is None, 1),
            (lambda module=None: module is None, 1),
            (lambda **given: "request" in given, 0),
        ):
            for around in (False, True):

                def show() -> str:
                    return "ok"

                group = hug.Group(requires=check if around else None)
                group.cli("show", requires=None if around else check)(show)
                with self.subTest(status=status, around=around):
                    self.assertEqual(run(group, "show"), status)
                    result = hug.CliRunner(group).invoke(["show"])
                    self.assertEqual(result.exit_code, status)

    def test_add_means_what_the_method_does(self):
        def show() -> str:
            return "shown"

        group, other = hug.Group(), hug.Group()
        group.add("cli", "say", show, {"result": "silent"}, tags=["quiet"])
        group.add("cli", "admin", show, requires=lambda: False)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(group.main(["say"]), 0)
        result = hug.CliRunner(group).invoke(["say"])
        self.assertEqual((out.getvalue(), result.stdout, result.exit_code), ("", "", 0))
        self.assertEqual(group.entries()[0].tags, ("quiet",))
        for interface in ("cli", "other"):

            def guarded() -> str:
                return "secret"

            hug.Group().add(interface, "admin", guarded, requires=lambda: False)
            other = hug.Group()
            other.get("/open")(guarded)
            with self.subTest(interface=interface), hug.TestClient(other) as client:
                self.assertEqual(client.get("/open").status_code, 403)
                self.assertRaises(PermissionError, hug.call, guarded)
                self.assertRaisesRegex(ValueError, "binding policy", offer, guarded)

    def test_a_guarded_group_marks_what_it_receives(self):
        """Whether it was filled before or after, and whatever can be called."""

        class Callable:
            __name__ = "callable"

            def __call__(self) -> str:
                return "secret"

        def added() -> str:
            return "secret"

        inner, called = hug.Group("inner"), Callable()
        inner.add("other", "added", added)
        outer = hug.Group(requires=lambda: False)
        outer.include(inner)
        outer.cli("called")(called)
        for function in (added, called):
            self.assertRaisesRegex(ValueError, "binding policy", offer, function)

    def test_managed_calls(self):
        for answer in (None, False, 0, ""):
            managed = hug.managed(requires=lambda answer=answer: answer)(lambda: "ran")
            with self.subTest(answer=answer), self.assertRaises(PermissionError):
                hug.call(managed)
        # Hug 2 hands any other answer to the caller instead of the result.
        managed = hug.managed(requires=lambda: "denied")(lambda: "ran")
        self.assertEqual(hug.call(managed), "denied")
        self.assertEqual(
            hug.call(hug.managed(requires=lambda: True)(lambda: "ran")), "ran"
        )


@dataclass
class Parcel:
    weight: float


class WholeNumbers(unittest.TestCase):
    """A float accepts a whole number of any size it can reach."""

    def test_nested_numbers(self):
        group = hug.Group()

        @group.post("/load")
        def load(
            total: float, parts: list[float], parcel: Parcel, parcels: list[Parcel]
        ) -> str:
            return repr((total, parts, parcel.weight, [p.weight for p in parcels]))

        for number in (2, 2**53 + 1, 2**70 + 1):
            body = {
                "total": number,
                "parts": [0.5, number],
                "parcel": {"weight": number},
                "parcels": [{"weight": 1}, {"weight": number}],
            }
            held = float(number)
            with self.subTest(number=number), hug.TestClient(group) as client:
                sent = client.post("/load", json=body)
                self.assertEqual(
                    sent.data, repr((held, [0.5, held], held, [1.0, held]))
                )


if __name__ == "__main__":
    unittest.main()
