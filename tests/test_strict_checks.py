"""A check allows a call by returning True. Every other answer refuses it."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass

import hug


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
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                self.assertEqual(group.main(["shown", "--by=main"]) or 0, 0)
            except SystemExit as stop:
                self.assertEqual(not stop.code, answer is True)
            except AssertionError:
                self.assertIsNot(answer, True)
        return ran

    def test_every_interface(self):
        self.assertEqual(self.reached(True), ["http", "runner", "main"])
        for answer in (None, False, 1, "yes", "denied", object()):
            with self.subTest(answer=answer):
                self.assertEqual(self.reached(answer), [])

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
