"""Typed page links are inert until the destination accepts a request."""

import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from pathlib import Path
from typing import Literal
import hug

def identify(request):
    Path("identified").touch()
    if request.authorization != "Demo staff" or Path("revoked").exists():
        raise PermissionError
    return "staff"

@hug.page("/")
def home():
    return hug.column(
        hug.link("Catalog", catalog),
        hug.link("Read & review", book, label="Poetry + café?#", path=7),
        hug.link("Private", private, number=3),
        hug.link("Options", options, level=2.5, open_now=False, mode="local"),
    )

@hug.page("/catalog")
def catalog():
    return hug.heading("Catalog home")

@hug.page("/books/{path}/{label}")
def book(path: int, *, label: str):
    Path("visited").touch()
    return hug.heading(f"{path + 1} {label}")

@hug.page("/private/{number}", provide={"_actor": identify})
def private(number: int, *, _actor):
    return hug.heading(f"{_actor} entry {number}")

@hug.page("/options/{mode}/{level}/{open_now}")
def options(level: float, open_now: bool, mode: Literal["local", "loan"]):
    return hug.heading(repr((level, open_now, mode)))

@hug.page("/one/{value}")
@hug.page("/two/{value}")
def twice(value: str):
    return hug.text(value)

@hug.get("/api")
def api():
    return "no"

@hug.page("/bad/{case}")
def invalid(case: str):
    targets = {
        "multiple": (twice, dict(value="x")),
        "api": (api, {}),
        "not-registered": (identify, {}),
        "wrong-type": (private, dict(number="3")),
        "bool-as-int": (private, dict(number=True)),
        "extra": (private, dict(number=3, _actor="staff")),
        "missing": (private, {}),
        "choice": (options, dict(level=2.5, open_now=True, mode="other")),
        "nonfinite": (options, dict(level=float("nan"), open_now=True, mode="local")),
        "slash": (book, dict(path=7, label="a/b")),
        "dots": (book, dict(path=7, label="..")),
        "percent": (book, dict(path=7, label="%2e")),
    }
    target, values = targets[case]
    return hug.link("Not available", target, **values)
"""


class CallableLinks(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def test_reverse_typed_path_without_visiting(self):
        status, _, body = request(self.host)
        self.assertEqual(status, 200)
        path = "/books/7/Poetry%20%2B%20caf%C3%A9%3F%23"
        self.assertIn(f'href="{path}">Read &amp; review</a>', body)
        self.assertIn('href="/catalog"', body)
        self.assertFalse((self.root / "visited").exists())
        self.assertIn("8 Poetry + café?#", request(self.host, path=path)[2])
        self.assertTrue((self.root / "visited").exists())
        self.assertIn('href="/options/local/2.5/false"', body)
        self.assertIn(
            "2.5, False", request(self.host, path="/options/local/2.5/false")[2]
        )

    def test_destination_still_requires_current_actor(self):
        self.assertIn('href="/private/3"', request(self.host)[2])
        self.assertFalse((self.root / "identified").exists())
        self.assertEqual(request(self.host, path="/private/3")[0], 403)
        auth = {"Authorization": "Demo staff"}
        self.assertIn("staff entry 3", request(self.host, path="/private/3", **auth)[2])
        (self.root / "revoked").touch()
        self.assertEqual(request(self.host, path="/private/3", **auth)[0], 403)

    def test_invalid_arguments_and_ambiguous_targets(self):
        for case in (
            "multiple",
            "api",
            "not-registered",
            "wrong-type",
            "bool-as-int",
            "extra",
            "missing",
            "choice",
            "nonfinite",
            "slash",
            "dots",
            "percent",
        ):
            with self.subTest(case=case):
                status, _, body = request(self.host, path="/bad/" + case)
                self.assertEqual(status, 500)
                self.assertNotIn("href=", body)
        self.assertFalse((self.root / "visited").exists())
        self.assertFalse((self.root / "identified").exists())
