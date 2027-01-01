"""A record as input means the same on every interface, and is built last."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import InitVar, dataclass, field
from datetime import date, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

import hug

CLI, HTTP = find_spec("_hug_cli"), find_spec("_hug_http")
TUI, STORAGE = find_spec("_hug_tui"), find_spec("_hug_storage")
built = []


@dataclass
class Part:
    sku: Annotated[str, hug.Length(min=1, max=5)]
    count: Annotated[int, "How many"] = 1

    def __post_init__(self):
        built.append(self.sku)


@dataclass
class Extra:
    on: bool = True
    day: date | None = None


@hug.not_before("start", field="end", message="End it later.")
@hug.require(lambda low, high: low <= high, field="high", message="Not below low.")
@dataclass(frozen=True)
class Parcel:
    part: Part
    low: int
    high: int = 5
    start: date = date(2027, 1, 1)
    end: date | None = None
    extra: Extra = field(default_factory=Extra)
    tags: list[str] = field(default_factory=list)
    password: str = "hidden"
    _rate: int = 3


def send(it: Parcel, n: int = 1) -> str:
    return f"{it.part.sku} {it.low} {it.high} {it.extra.on} {it.tags} {it._rate} {n}"


@dataclass(slots=True)
class Node:
    value: int
    next: "Node"


@dataclass
class Given:
    a: int
    b: InitVar[int]


@dataclass
class Private:
    a: int
    _b: int


@dataclass(init=False)
class Bare:
    a: int


@dataclass
class Fresh:
    a: dict[str, int] = field(default_factory=dict)


@dataclass
class Shared:
    part: Parcel = Parcel(Part("x"), 1)


@dataclass
class Moment:
    at: datetime
    made: int = field(default=1, init=False)


@dataclass
class Hidden:
    _a: int = 1


GOOD = {"it.part.sku": "tea", "it.low": 1}


class Core(unittest.TestCase):
    def setUp(self):
        built.clear()

    def test_description(self):
        about = hug.describe(send)
        found = {item["name"]: item for item in about["inputs"]}
        self.assertEqual(
            list(found),
            [
                *("it.part.sku", "it.part.count", "it.low", "it.high", "it.start"),
                *("it.end", "it.extra.on", "it.extra.day", "it.tags", "it.password"),
                "n",
            ],
        )
        self.assertEqual(
            [name for name, item in found.items() if item["required"]], [*GOOD]
        )
        self.assertEqual(found["it.part.count"]["help"], "How many")
        self.assertEqual(found["it.tags"]["default"], [])
        self.assertNotIn("default", found["it.password"])
        self.assertTrue(found["it.password"]["sensitive"])
        self.assertEqual(
            [(rule["field"], rule["text"]) for rule in about["rules"]],
            [
                ("it.end", "it.end must not be before it.start."),
                ("it.high", "Checked only when the function is called."),
            ],
        )
        self.assertEqual(json.loads(json.dumps(about)), about)
        self.assertEqual(built, [])

    def test_call(self):
        prepared = hug.prepare(send)
        self.assertEqual(
            prepared.call(GOOD, "json"), "tea 1 5 True [] 3 1", "only defaults"
        )
        given = GOOD | {"it.extra.on": "no", "n": "2"}
        self.assertEqual(prepared.call(given, "text"), "tea 1 5 False [] 3 2")
        built.clear()
        for more, name in (
            ({"it.low": "x"}, "it.low"),
            ({"it.low": 9}, "it.high"),
            ({"it.end": "2026-01-01"}, "it.end"),
            ({"it.part.sku": ""}, "it.part.sku"),
            ({"it._rate": 1}, ""),
            ({"it": {}}, ""),
            ({"n": None}, "n"),
        ):
            with self.subTest(more=more):
                with self.assertRaises(hug.InputError) as caught:
                    prepared.call(GOOD | more, "json")
                self.assertEqual(caught.exception.field, name)
        with self.assertRaises(hug.InputError) as caught:
            prepared.call({"it.part.sku": "tea"}, "json")
        self.assertEqual(caught.exception.field, "it.low")
        self.assertEqual(built, [], "No record is built for a call that fails.")

    def test_a_record_from_python(self):
        """It is checked as it is, and arrives as the same object."""
        seen = []

        @hug.local
        def keep(it: Parcel, n: int = 1) -> int:
            seen.append(it)
            return n

        given = Parcel(Part("tea"), 1, _rate=8)
        self.assertEqual(keep(given, 2), 2)
        self.assertIs(seen[0], given)
        for wrong, name in (
            (Parcel(Part("too long"), 1), "it.part.sku"),
            (Parcel(Part("tea"), 9), "it.high"),
            (Parcel(Part("tea"), "1"), "it.low"),
            (Parcel(None, 1), "it.part"),
            ({"low": 1}, "it"),
            (None, "it"),
        ):
            with self.subTest(wrong=wrong):
                with self.assertRaises(hug.InputError) as caught:
                    keep(wrong)
                self.assertEqual(caught.exception.field, name)
        self.assertEqual(len(seen), 1)

    def test_a_record_and_its_field_cannot_both_be_given(self):
        given = Parcel(Part("tea"), 1)
        for path, value in (("it.low", 3), ("it.part.sku", "new")):
            with self.assertRaises(hug.InputError) as caught:
                hug.prepare(send).call({"it": given, path: value})
            self.assertEqual(caught.exception.field, path)

    def test_a_rule_added_later(self):
        @dataclass
        class Late:
            a: int = 1

        def late(it: Late) -> int:
            return it.a

        prepared = hug.prepare(late)
        self.assertEqual(prepared.call({}), 1)
        hug.require(lambda a: a > 1, field="a", message="More.")(Late)
        with self.assertRaises(hug.RuleError):
            prepared.call({})

    def test_moments_and_generated_fields(self):
        def at(it: Moment) -> str:
            return f"{it.at} {it.made}"

        prepared = hug.prepare(at)
        given = {"it.at": "2027-01-02T03:04"}
        self.assertEqual(prepared.call(given, "json"), "2027-01-02 03:04:00 1")
        for name, value in (("it.at", "2027-01-02T03:04Z"), ("it.made", 2)):
            with self.assertRaises(hug.InputError):
                prepared.call(given | {name: value}, "json")

    def test_what_cannot_be_an_input(self):
        for kind in (Node, Given, Private, Bare, Fresh, Shared, Hidden):

            def take(it: kind) -> None: ...  # type: ignore[valid-type]

            with self.subTest(kind=kind.__name__), self.assertRaises(TypeError):
                hug.prepare(take)

        def default(it: Extra = Extra()) -> None: ...  # noqa: B008

        def maybe(it: Extra | None = None) -> None: ...

        def several(it: list[Extra]) -> None: ...

        def marked(it: Annotated[Extra, 5]) -> None: ...

        for function in (default, maybe, several, marked):
            with (
                self.subTest(function=function.__name__),
                self.assertRaises(TypeError),
            ):
                hug.prepare(function)


SCRIPT = """
from dataclasses import dataclass, field
import hug

@dataclass
class Extra:
    on: bool = True
    zip_code: str = "-"

@hug.require(lambda low, high: low <= high, field="high", message="Not below low.")
@dataclass
class Parcel:
    low: int
    high: int = 5
    extra: Extra = field(default_factory=Extra)

def send(it: Parcel, n: int = 1) -> str:
    return f"{it} {n}"

command = hug.Command(send, result="print")
group = hug.Group()
group.cli(send)
if __name__ == "__main__":
    raise SystemExit(START.main())
"""


@unittest.skipUnless(CLI, "needs hug-cli")
class Commands(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_(self, *words):
        return subprocess.run(
            [sys.executable, *words],
            cwd=self.folder,
            input="",
            capture_output=True,
            text=True,
            check=False,
        )

    def test_options(self):
        path = self.folder / "parcels.py"
        for start, words in (("command", []), ("group", ["send"])):
            path.write_text(SCRIPT.replace("START", start), "utf-8")

            def run(*more, words=words):
                return self.run_("-I", "parcels.py", *words, *more)

            with self.subTest(start=start):
                done = run("--it.low", "1", "--no-it.extra.on", "--it.extra.zip-code=2")
                wanted = "Parcel(low=1, high=5, extra=Extra(on=False, zip_code='2')) 1"
                self.assertEqual((done.stdout, done.stderr), (wanted + "\n", ""))
                shown = run("--help").stdout
                for flag in ("--it.low", "--it.high", "--it.extra.zip-code", "--n"):
                    self.assertIn(flag, shown)
                for more in (
                    ["--it.low", "x"],
                    ["--it.low", "9"],
                    ["--low", "1"],
                    ["1"],
                    [],
                ):
                    done = run(*more)
                    self.assertEqual((done.returncode, done.stdout), (2, ""), more)
                self.assertIn("Not below low.", run("--it.low", "9").stderr)

    def test_it_is_not_saved(self):
        """The saved plan would not notice another shape of the class."""
        path = self.folder / "parcels.py"
        path.write_text(SCRIPT.replace("START", "command"), "utf-8")
        for name in ("command", "group"):
            done = self.run_("-m", "hug", "save", f"parcels:{name}", "go.py")
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("takes a record", done.stderr)
            self.assertFalse((self.folder / "go.py").exists())


@unittest.skipUnless(TUI, "needs hug-tui")
class Form(unittest.TestCase):
    def test_fields(self):
        from hug._tui_form import Form

        form = Form(send)
        names = [item["name"] for item in form.inputs]
        self.assertIn("it.part.sku", names)
        form.draft = {"it.part.sku": "tea", "it.low": "9"}
        self.assertEqual(form.answer(), "it.high: Not below low.")
        form.draft["it.low"] = "2"
        form.draft["it.tags"] = "a 'b c'"
        self.assertEqual(form.answer(), "tea 2 5 True ['a', 'b c'] 3 1")


@unittest.skipUnless(HTTP and STORAGE, "needs hug-http and hug-storage")
class Stored(unittest.TestCase):
    def test_a_duplicate_names_the_input(self):
        """One record for the store, the request and its correction."""

        @dataclass
        class Order:
            sku: Annotated[str, hug.Unique()]
            count: int = 1

        store = hug.store.memory()
        orders = store.collection("orders", Order)
        app = hug.Group()

        @app.post("/orders")
        def alone(order: Order) -> int:
            orders.add(order)
            return order.count

        @app.post("/named")
        def named(order: Order, n: int = 1) -> int:
            orders.add(order)
            return n

        @app.post("/single")
        def single(sku: str) -> int:
            orders.add(Order(sku))
            return 1

        quiet = io.StringIO()
        with (
            redirect_stdout(quiet),
            redirect_stderr(quiet),
            hug.TestClient(app) as client,
        ):
            good = client.post("/orders", json={"sku": "a"})
            self.assertEqual(good.status_code, 200, good.text)
            for path, body, name in (
                ("/orders", {"sku": "a"}, "order.sku"),
                ("/named", {"order": {"sku": "a"}}, "order.sku"),
                ("/single", {"sku": "a"}, "sku"),
            ):
                with self.subTest(path=path):
                    reply = client.post(path, json=body)
                    self.assertEqual(reply.status_code, 400, reply.text)
                    (error,) = reply.json()["errors"]
                    self.assertEqual(error["field"], name)
                    self.assertEqual(error["code"], "input_error")
        self.assertEqual(len(orders.recent().items), 1)


if __name__ == "__main__":
    unittest.main()
