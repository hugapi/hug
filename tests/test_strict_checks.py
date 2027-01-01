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


class ExactFloats(unittest.TestCase):
    """JSON integers beyond 64 bits reach the field they would have changed."""

    def test_nested_numbers(self):
        group = hug.Group()

        @group.post("/load")
        def load(
            total: float, parts: list[float], parcel: Parcel, parcels: list[Parcel]
        ) -> str:
            return repr((total, parts, parcel.weight, [p.weight for p in parcels]))

        fits, changed = 2**70, 2**70 + 1
        body = {
            "total": fits,
            "parts": [0.5, fits],
            "parcel": {"weight": fits},
            "parcels": [{"weight": 1}, {"weight": fits}],
        }
        with hug.TestClient(group) as client:
            sent = client.post("/load", json=body)
            held = float(fits)
            self.assertEqual(sent.data, repr((held, [0.5, held], held, [1.0, held])))
            for field, value in (
                ("total", changed),
                ("parts", [0.5, changed]),
                ("parcel", {"weight": changed}),
                ("parcels", [{"weight": 1}, {"weight": changed}]),
            ):
                with self.subTest(field=field):
                    sent = client.post("/load", json=body | {field: value})
                    self.assertEqual(sent.status_code, 400)
                    error = sent.data["errors"][0]
                    self.assertTrue(error["field"].startswith(field), error)
                    self.assertIn("keeps every digit", error["message"])


if __name__ == "__main__":
    unittest.main()
