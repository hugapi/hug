"""The hug core alone. Run where the hug wheel from packages/core is installed.

python -I packages/tests/test_core.py
"""

import functools
import inspect
import json
import subprocess
import sys
import unittest
from dataclasses import dataclass
from dataclasses import field as record_field
from datetime import UTC, date, datetime, time, timedelta, timezone
from enum import Enum
from importlib.util import find_spec
from pathlib import Path, PurePosixPath
from typing import Annotated, List, Literal, NotRequired, TypedDict, Unpack  # noqa: UP035
from zoneinfo import ZoneInfo

import hug

ROOT = Path(__file__).resolve().parents[2]


def fresh(source, *args):
    """Run source in a new process, where nothing is imported yet."""
    result = subprocess.run(
        [sys.executable, "-I", "-c", source, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return result.returncode, result.stdout, result.stderr


class Local(unittest.TestCase):
    def setUp(self):
        self.calls = []

        @hug.local
        @hug.require(lambda seats: seats != 7, field="seats", message="Seven is taken.")
        @hug.ensure(lambda result, seats: result != f"Eve {seats}")
        def book(
            name: str,
            seats: Annotated[int, hug.Range(ge=1, le=8)] = 2,
            *,
            note: str = "",
        ) -> str:
            """Book a table."""
            self.calls.append((name, seats, note))
            return f"{name} {seats}{note}"

        self.book = book

    def test_every_python_reads_the_same_times(self):
        def meet(*, at: time, until: datetime) -> str:
            return f"{at} {until}"

        call = hug.prepare(meet).call
        noon = {"at": "12:00", "until": "2027-01-31T12:00"}
        self.assertEqual(call(noon, "text"), "12:00:00 2027-01-31 12:00:00")
        # Python 3.14 alone reads 24:00, as the start of the same or the next day.
        for wrong in ({"at": "24:00"}, {"until": "2027-01-31T24:00"}):
            for source in ("text", "json"):
                with self.subTest(wrong=wrong, source=source):
                    self.assertRaises(hug.InputError, call, noon | wrong, source)

    def test_ordinary_calls(self):
        self.assertEqual(self.book("Ada"), "Ada 2")
        self.assertEqual(self.book("Ada", 3, note="!"), "Ada 3!")
        self.assertEqual(self.book(seats=4, name="Ada"), "Ada 4")
        self.assertEqual(self.book.__doc__, "Book a table.")
        # The function below the decorator has no checks at all.
        self.assertEqual(self.book.__wrapped__("Ada", 7), "Ada 7")

    def test_bad_input_raises_before_the_call(self):
        for given, field, message in (
            ({"name": "Ada", "seats": 9}, "seats", "at least 1 and at most 8"),
            ({"name": "Ada", "seats": 7}, "seats", "Seven is taken."),
            ({"name": "Ada", "seats": "3"}, "seats", "a whole number"),
            ({"name": "Ada", "seats": True}, "seats", "a whole number"),
            ({"name": "Ada", "seats": 3.0}, "seats", "a whole number"),
            ({"name": "Ada", "seats": None}, "seats", "a whole number"),
            ({"seats": 3}, "name", "Required."),
            ({"name": "Ada", "other": 1}, "", "The inputs are: name, seats, note."),
        ):
            with self.subTest(given), self.assertRaises(hug.InputError) as caught:
                self.book(**given)
            self.assertEqual(caught.exception.field, field)
            self.assertIn(message, caught.exception.message)
        for args, given in ((("a", 1, "x"), {}), (("a",), {"name": "b"})):
            with self.assertRaises(TypeError):
                self.book(*args, **given)
        self.assertEqual(self.calls, [])

    def test_a_broken_promise_withholds_the_result(self):
        with self.assertRaises(hug.GuaranteeError) as caught:
            self.book("Eve")
        self.assertNotIn("Eve", str(caught.exception))
        self.assertEqual(len(self.calls), 1)

    def test_text_is_read_only_when_asked(self):
        def add(*, count: int, on: date, loud: bool = False) -> str:
            return f"{count} {on} {loud}"

        typed = hug.local(text=True)(add)
        self.assertEqual(
            typed(count="2", on="2027-01-31", loud="yes"), "2 2027-01-31 True"
        )
        self.assertEqual(typed(count=2, on=date(2027, 1, 31)), "2 2027-01-31 False")
        with self.assertRaises(hug.InputError):
            typed(count=2.0, on="2027-01-31")
        with self.assertRaises(hug.InputError):
            hug.local(add)(count="2", on=date(2027, 1, 31))

    def test_a_rule_above_the_decorator_counts(self):
        @hug.require(lambda count: count > 0, field="count", message="More.")
        @hug.local
        def add(count: int) -> int:
            return count

        with self.assertRaises(hug.InputError):
            add(0)
        hug.require(lambda count: count < 9, field="count", message="Less.")(add)
        with self.assertRaises(hug.RuleError):
            add(5)

    def test_a_setting_of_hug_2_names_its_new_home(self):
        with self.assertRaisesRegex(TypeError, "hug.managed"):
            hug.local(version=2)

    def test_a_policy_of_another_interface_is_refused(self):
        def add(count: int) -> int:
            self.calls.append(count)
            return count

        local = hug.local(add)
        self.assertEqual(local(1), 1)
        add.__hug_protected__ = True
        with self.assertRaises(TypeError):
            local(2)
        with self.assertRaises(TypeError):
            hug.local(add)
        self.assertEqual(self.calls, [1])

    def test_a_policy_above_the_decorator_is_refused(self):
        @hug.local
        def add(count: int) -> int:
            self.calls.append(count)
            return count

        prepared = hug.prepare(add)
        self.assertEqual((add(1), prepared.call({"count": 1})), (1, 1))
        add.note = "harmless"
        self.assertEqual(add(1), 1)
        add.__hug_protected__ = True
        for call in (
            lambda: add(2),
            lambda: prepared.call({"count": 2}),
            lambda: hug.prepare(add),
        ):
            with self.assertRaisesRegex(TypeError, "policy"):
                call()
        self.assertEqual(self.calls, [1, 1, 1])

    def test_another_decorator_is_never_skipped(self):
        """functools.wraps copies what hug.local left on the function."""

        @hug.local
        def remove(count: int) -> int:
            self.calls.append(count)
            return count

        @functools.wraps(remove)
        def admin_only(*args, **kwargs):
            raise PermissionError

        for use in (
            hug.prepare,
            hug.local,
            hug.describe,
            hug.example(count=1),
            hug.ensure(lambda result: result > 0),
        ):
            with self.assertRaises(TypeError):
                use(admin_only)
        self.assertEqual(self.calls, [])

    def test_an_interface_cannot_loosen_the_checks(self):
        def add(*, count: Annotated[int, hug.Range(ge=9)], top: int = 9) -> int:
            return count

        hug.require(lambda count, top: count <= top, field="count", message="Less.")(
            add
        )
        prepared = hug.prepare(add)
        prepared.description["inputs"][0]["limits"].clear()
        prepared.description["inputs"][0].pop("limits")
        prepared.defaults["top"] = 99
        for count in (1, 10):
            with self.assertRaises(hug.InputError):
                prepared.call({"count": count})
        self.assertEqual(prepared.call({"count": 9}), 9)

    def test_a_path_can_be_opened(self):
        @hug.local
        def read(path: Path) -> str:
            return path.name

        self.assertEqual(read(Path("a")), "a")
        with self.assertRaises(hug.InputError):
            read(PurePosixPath("a"))

    def test_a_rule_that_fails_is_not_a_correction(self):
        @hug.local
        @hug.require(lambda count: 1 / count > 0, field="count", message="No.")
        def divide(count: int) -> int:
            self.calls.append(count)
            return count

        @hug.local
        @hug.require(lambda count: count, field="count", message="No.")
        def truthy(count: int) -> int:
            self.calls.append(count)
            return count

        for call in (divide, truthy):
            with self.assertRaises(hug.RuleError) as caught:
                call(0)
            self.assertNotIn("division", str(caught.exception))
        self.assertEqual(self.calls, [])

    def test_a_guarantee_sees_a_copy(self):
        def spoil(result):
            result.clear()
            return True

        @hug.local
        @hug.ensure(spoil)
        def many() -> list[str]:
            return ["a"]

        self.assertEqual(many(), ["a"])

    def test_a_result_must_fit_its_type(self):
        @hug.local
        def wrong() -> int:
            return "private"

        with self.assertRaises(hug.GuaranteeError) as caught:
            wrong()
        self.assertNotIn("private", str(caught.exception))


class Rules(unittest.TestCase):
    def test_dates_around_a_repeated_hour(self):
        @hug.local
        @hug.not_before("start", field="end", message="Later.")
        def span(*, start: datetime, end: datetime | None = None) -> str:
            return "ok"

        at = datetime(2027, 1, 1, 9)
        east = timezone(timedelta(hours=2))
        self.assertEqual(span(start=at), "ok")
        self.assertEqual(span(start=at, end=at), "ok")
        self.assertEqual(
            span(start=at.replace(tzinfo=east), end=at.replace(hour=7, tzinfo=UTC)),
            "ok",
        )
        for end in (at - timedelta(1), at.replace(tzinfo=UTC)):
            with self.assertRaises(hug.InputError):
                span(start=at, end=end)

    def test_a_rule_above_a_record(self):
        from hug._check import evaluate

        positive = hug.requires_positive("minutes", field="alarm", message="Time it.")

        @positive
        @hug.require(lambda minutes: minutes < 9, field="minutes", message="Less.")
        @dataclass
        class Base:
            minutes: int
            alarm: bool = False
            saved: bool = record_field(default=False, init=False)

        rules = Base.__hug_require__
        self.assertEqual([rule[2] for rule in rules], ["alarm", "minutes"])
        with self.assertRaises(hug.InputError) as caught:
            evaluate(rules, {"minutes": 0, "alarm": True}.get, "job.")
        self.assertEqual(caught.exception.field, "job.alarm")
        with self.assertRaises(hug.RuleError):
            evaluate(rules, {"minutes": "1", "alarm": True}.get)
        self.assertEqual(Base(99).minutes, 99)

        @hug.require(lambda minutes: minutes > 1, field="minutes", message="More.")
        @dataclass
        class Child(Base):
            pass

        self.assertEqual(len(Child.__dict__["__hug_require__"]), 1)
        for wrong in (
            lambda: positive(type("Plain", (), {})),
            lambda: hug.ensure(lambda result: True)(Base),
            lambda: hug.required_if("saved", field="alarm", message="No.")(Base),
        ):
            with self.assertRaises((TypeError, ValueError)):
                wrong()

    def test_required_if_an_enum_member_matches(self):
        from hug._rules import Dependency

        class Kind(Enum):
            CARD = "card"
            CASH = "cash"

        rule = Dependency("required_if", "kind", "number", "card")
        self.assertFalse(rule(kind=Kind.CARD, number=""))
        self.assertTrue(rule(kind=Kind.CASH, number=""))

    def test_required_if_a_choice_matches(self):
        @hug.local
        @hug.required_if("how", field="room", message="Name it.", equals="room")
        def deliver(*, how: Literal["room", "desk"], room: str = "") -> str:
            return how + room

        self.assertEqual(deliver(how="desk"), "desk")
        self.assertEqual(deliver(how="room", room="4"), "room4")
        with self.assertRaises(hug.InputError):
            deliver(how="room", room="  ")

    def test_declarations_that_cannot_work(self):
        def add(*, count: int = 1, name: str = "", on: bool = False, api_key: str = ""):
            return count

        def refuse(*rules):
            def target(*, count: int = 1, name: str = "", on: bool = False) -> int:
                return count

            for rule in rules:
                target = rule(target)
            with self.assertRaises((TypeError, ValueError)):
                hug.describe(target)

        text = {"message": "No."}
        refuse(hug.required_if("count", field="name", **text))
        refuse(hug.required_if("name", field="name2", **text))
        refuse(hug.required_if("name", field="count", equals="x", **text))
        refuse(hug.requires_positive("name", field="on", **text))
        refuse(hug.not_before("count", field="name", **text))
        refuse(hug.require(lambda other: True, field="other", **text))
        refuse(hug.ensure(lambda result, other: True))
        for make in (
            lambda: hug.require(lambda a: True, field="b", message="No."),
            lambda: hug.require(lambda a: True, field="a", message=""),
            lambda: hug.require(lambda a: True, field="a", message="two\nlines"),
            lambda: hug.require(lambda api_key: True, field="api_key", message="No."),
            lambda: hug.require(lambda *a: True, field="a", message="No."),
            lambda: hug.ensure(lambda value: True),
            lambda: hug.not_before("a", field="a", message="No."),
            lambda: hug.example(api_key="x"),
            lambda: hug.example(other=1)(add),
            lambda: hug.example(count=object()),
            lambda: hug.example()(lambda count: count),
            lambda: hug.example(count=1)(Path),
            lambda: hug.Duration("days"),
        ):
            with self.assertRaises((TypeError, ValueError)):
                make()

    def test_bounds_no_value_can_meet(self):
        for kind, mark in (
            (int, hug.Range()),
            (int, hug.Range(ge=2, le=1)),
            (int, hug.Range(gt=1, lt=2)),
            (int, hug.Range(ge=1, gt=1)),
            (int, hug.Range(ge=2**63)),
            (int, hug.Range(ge=1.5)),
            (float, hug.Range(gt=1, lt=1)),
            (float, hug.Range(ge=float("nan"))),
            (float, hug.Range(ge=2**53 + 1)),
            (str, hug.Length(min=-1)),
            (str, hug.Range(ge=1)),
            (int, hug.Length(min=1)),
            (int, hug.Email()),
            (list[str], hug.Length(min=1)),
        ):

            def probe(*, value):
                return value

            probe.__annotations__["value"] = Annotated[kind, mark]
            with self.subTest(kind=kind, mark=mark), self.assertRaises(ValueError):
                hug.describe(probe)

    def test_times_with_and_without_a_zone(self):
        @hug.local
        @hug.not_before("start", field="end", message="Later.")
        def book(start: time, end: time) -> bool:
            return True

        self.assertTrue(book(time(9), time(10)))
        self.assertTrue(book(time(9, tzinfo=UTC), time(10, tzinfo=UTC)))
        with self.assertRaises(hug.InputError):
            book(time(9, tzinfo=UTC), time(10))

    def test_both_sides_of_a_repeated_hour(self):
        """The later fold is an hour later, though the clock shows less."""
        zone = ZoneInfo("America/New_York")

        @hug.local
        @hug.not_before("start", field="end", message="Later.")
        def book(start: datetime, end: datetime) -> bool:
            return True

        first = datetime(2026, 11, 1, 1, 50, tzinfo=zone)
        second = datetime(2026, 11, 1, 1, 10, tzinfo=zone, fold=1)
        self.assertTrue(book(first, second))
        with self.assertRaises(hug.InputError):
            book(second, first)


class Options(TypedDict, total=False):
    count: Annotated[int, hug.Range(ge=1)]
    name: NotRequired[str]


class Describe(unittest.TestCase):
    def test_everything_a_caller_needs(self):
        @hug.example(seats=2).named("A pair").returns("2")
        @hug.example(seats=9).raises(hug.InputError, field="seats")
        @hug.require(lambda seats: seats != 7, field="seats", message="Seven is taken.")
        @hug.requires_positive("seats", field="window", message="Pick a seat.")
        def book(
            seats: Annotated[int, hug.Range(le=8), "How many."],
            *,
            window: bool = False,
            api_key: str = "hidden-default",
            until: date | None = None,
            where: Path = Path("a"),
        ) -> str:
            """Book a table."""
            return str(seats)

        found = hug.describe(book)
        self.assertEqual(json.loads(json.dumps(found)), found)
        self.assertNotIn("hidden-default", json.dumps(found))
        inputs = {item["name"]: item for item in found["inputs"]}
        self.assertEqual(
            inputs["seats"],
            {
                "name": "seats",
                "kind": "int",
                "help": "How many.",
                "limits": {"le": 8},
                "requirement": "Must be at most 8.",
                "required": True,
            },
        )
        self.assertEqual(inputs["api_key"]["sensitive"], True)
        self.assertEqual(inputs["until"]["nullable"], True)
        self.assertEqual(inputs["where"]["default"], "a")
        self.assertEqual(
            [(rule["kind"], rule["text"]) for rule in found["rules"]],
            [
                ("custom", "Checked only when the function is called."),
                ("requires_positive", "window needs seats above 0."),
            ],
        )
        self.assertEqual(
            found["examples"],
            [
                {"inputs": {"seats": 2}, "name": "A pair", "returns": "2"},
                {"inputs": {"seats": 9}, "raises": "InputError", "field": "seats"},
            ],
        )

    def test_an_unpacked_schema(self):
        def run(**options: Unpack[Options]) -> str:
            return str(options)

        prepared = hug.prepare(run)
        self.assertEqual(prepared.call({"count": 1}), "{'count': 1}")
        with self.assertRaises(hug.InputError):
            prepared.call({"count": 0})
        ruled = hug.require(lambda count: True, field="count", message="No.")(run)
        with self.assertRaisesRegex(ValueError, "left out"):
            hug.prepare(ruled)

    def test_what_it_cannot_hold_is_refused(self):
        async def later(count: int): ...

        def stream(count: int):
            yield count

        def args(*count: int): ...

        def positional(count: int, /): ...

        def untyped(count): ...

        def union(count: int | str): ...

        def mapping(count: dict): ...

        def private(_count: int): ...

        def mixed(count: Literal[1, "a"]): ...

        class Call:
            def __call__(self, count: int): ...

        for function in (
            *(later, stream, args, positional, untyped, union, mapping, private),
            *(mixed, Call(), print, Call, lambda count: count),
        ):
            with self.subTest(function), self.assertRaises(TypeError):
                hug.describe(function)

    def test_rules_of_other_libraries(self):
        """Translate what means the same. Refuse the rest, never ignore it."""
        source = """
import sys, types, hug
from typing import Annotated
for name in ("annotated_types", "pydantic.types"):
    sys.modules[name] = types.ModuleType(name)
class Ge:
    def __init__(self, ge): self.ge = ge
class MultipleOf: ...
class Strict: ...
Ge.__module__ = MultipleOf.__module__ = "annotated_types"
Strict.__module__ = "pydantic.types"
def f(mark):
    def probe(*, value): return value
    probe.__annotations__["value"] = Annotated[int, mark]
    return hug.describe(probe)["inputs"][0]
assert f(Ge(3))["limits"] == {"ge": 3}
for mark in (MultipleOf(), Strict()):
    try: f(mark)
    except TypeError as error: assert "cannot check" in str(error)
    else: raise SystemExit("ignored a rule")
"""
        self.assertEqual(fresh(source), (0, "", ""))

    def test_a_rule_on_the_result_is_checked_or_refused(self):
        class Record: ...

        @hug.local
        def count() -> Annotated[int, hug.Range(ge=1)]:
            return 0

        with self.assertRaises(hug.GuaranteeError):
            count()

        def many() -> list[Annotated[int, hug.Range(ge=1)]]: ...
        def either() -> Annotated[int, hug.Range(ge=1)] | str: ...
        def record() -> Annotated[Record, hug.NonEmpty()]: ...

        for function in (many, either, record):
            with self.subTest(function), self.assertRaises(TypeError):
                hug.describe(function)

        def plain() -> Annotated[Record, "An order."]: ...

        self.assertIsNone(hug.describe(plain)["result"])
        mark = object()

        def marked() -> Annotated[int, mark]: ...

        self.assertEqual(hug.prepare(marked).markers["return"], (mark,))

    def test_declarations_that_say_too_little(self):
        class Later(TypedDict):
            x: "Missing"  # noqa: F821

        def bare(x: List): ...  # noqa: UP006
        def unknown(**options: Unpack[Later]): ...

        @hug.example(other=1)
        def example(**options: Unpack[Options]): ...

        @hug.example(path="a").raises(hug.InputError, field="other")
        def field(**options: Unpack[Options]): ...

        def replaced(x: int, y: int = 1): ...

        replaced.__signature__ = inspect.signature(lambda x: x)
        for function in (bare, unknown, example, field, replaced):
            with self.subTest(function), self.assertRaises((TypeError, ValueError)):
                hug.describe(function)

    def test_defaults_that_json_cannot_hold(self):
        def f(*, size: int = 10**5000, text: str = "\ud800") -> None: ...

        found = hug.describe(f)["inputs"]
        json.dumps(found).encode()
        for item in found:
            self.assertTrue(item["computed"])


class Groups(unittest.TestCase):
    """Without any interface: a group is only what was declared."""

    def setUp(self):
        self.asked = []

    def check(self, name, answer=True):
        def ask():
            self.asked.append(name)
            return answer

        return ask

    def test_what_an_interface_does_not_get(self):
        routes, app = hug.Group("routes"), hug.Group()
        routes.add("http", "get /", self.check("a"))
        routes.add("cli", "go", self.check("a"))
        app.include(routes, cli=False)
        app.include(routes, name="tools", http=False)
        with self.assertRaisesRegex(ValueError, "already"):
            app.include(routes, name="tools", http=False)
        found = [(e.interface, e.path) for e in app.entries()]
        self.assertEqual(found, [("http", ("routes",)), ("cli", ("tools",))])
        self.assertEqual(app.entries("cli")[0].groups, (routes,))
        with self.assertRaises(TypeError):
            app.include(routes, cli=0)

    def test_what_an_interface_reads(self):
        def work(): ...

        first, second, third = map(self.check, "abc")
        app = hug.Group(tags=("all",), requires=first)
        admin = hug.Group("admin", tags=("staff", "all"), requires=[second, first])
        flat = hug.Group(requires=third)
        admin.include(flat)
        app.include(admin)
        # Everything added later belongs to it too.
        flat.add("mine", "go", work, {"a": 1}, requires=third, tags=("x",))
        app.add("other", "go", work)
        (entry,) = app.entries("mine")
        self.assertEqual((entry.path, entry.groups), (("admin",), (admin,)))
        self.assertEqual((entry.name, entry.settings), ("go", {"a": 1}))
        self.assertIs(entry.function, work)
        self.assertEqual(entry.tags, ("all", "staff", "x"))
        self.assertEqual(entry.requires, (first, second, third))
        self.assertEqual(len(app.entries()), 2)
        entry.permit()
        self.assertEqual(self.asked, ["a", "b", "c"])
        # Reading it twice adds nothing, and a group on its own keeps its checks.
        entry.settings["a"] = 2
        self.assertEqual(app.entries("mine")[0].settings, {"a": 1})
        self.assertIsInstance(entry, hug.Entry)
        self.assertEqual(app.entries("mine")[0].requires, entry.requires)
        self.assertEqual(flat.entries()[0].requires, (third,))

    def test_only_true_permits(self):
        def work(): ...
        def refuse():
            raise PermissionError("private")

        def broken():
            raise LookupError("private")

        for answer in (False, None, 1, "yes", [True]):
            app = hug.Group(requires=self.check("a", answer))
            app.add("mine", "go", work, requires=self.check("never"))
            with self.assertRaisesRegex(PermissionError, "Permission denied"):
                app.entries()[0].permit()
        self.assertNotIn("never", self.asked)
        for check in (refuse, broken):
            app = hug.Group()
            app.add("mine", "go", work, requires=check)
            with self.assertRaises(PermissionError) as caught:
                app.entries()[0].permit()
            self.assertNotIn("private", str(caught.exception))
            self.assertTrue(caught.exception.__suppress_context__)

    def test_mistakes(self):
        async def later():
            return True

        def endless():
            yield True

        class Later:
            async def __call__(self):
                return True

        class Guard:
            async def later(self):
                return True

        partial = functools.partial
        for check in (
            *(later, endless, Later(), Guard().later, "admin", 1, [True]),
            *(partial(later), partial(partial(Guard().later)), partial(Later())),
        ):
            with self.subTest(check), self.assertRaises(TypeError):
                hug.Group(requires=check)
        for name in ("two words", "-x", "_x", "a/b", 1, 0, None, False, []):
            with self.subTest(name), self.assertRaises(ValueError):
                hug.Group(name)
            if name is not None:
                with self.assertRaises(ValueError):
                    hug.Group().include(hug.Group("a"), name=name)
        for settings in (
            {"tags": "a"},
            {"description": 1},
            {"version": 2},
            {"prefx": "/a"},
        ):
            with self.assertRaises(TypeError):
                hug.Group(**settings)
        first, second, third = hug.Group("a"), hug.Group("b"), hug.Group("c")
        first.include(second)
        second.include(third)
        for outer, inner in ((first, first), (third, first), (second, first)):
            with self.assertRaisesRegex(ValueError, "inside itself"):
                outer.include(inner)
        with self.assertRaisesRegex(ValueError, "already"):
            first.include(hug.Group("b"))
        with self.assertRaises(AttributeError):
            first.requires = ()
        with self.assertRaises(AttributeError):
            first.typo()
        first.add("mine", "go", self.check("a"))
        with self.assertRaises(ValueError):
            first.add("mine", "go", self.check("a"))
        with self.assertRaises(TypeError):
            first.add("mine", "other", "go")


class Import(unittest.TestCase):
    @unittest.skipIf(hug._dev, "hug-dev loads more for a group")
    def test_importing_rules_stays_light(self):
        """Each of these would cost more than the rest of a small command."""
        heavy = ["typing", "inspect", "re", "dataclasses", "json", "datetime", "enum"]
        source = f"""
import sys
before = set(sys.modules)
import hug
hug.Range, hug.require, hug.example, hug.local, hug.Group(), hug.InputError, hug.GuaranteeError
print(*(set({heavy}) & (set(sys.modules) - before)))
"""
        self.assertEqual(fresh(source), (0, "\n", ""))

    def test_without_an_interface(self):
        """Say what to install. This runs in an environment without hug-cli."""
        if find_spec("_hug_cli"):
            self.skipTest("hug-cli is installed")
        self.assertNotIn("Command", hug.__all__)
        with self.assertRaisesRegex(ImportError, r"hug\[cli\]"):
            hug.Command  # noqa: B018
        with self.assertRaisesRegex(
            ImportError, r"Group\.cli needs hug-cli.*hug\[cli\]"
        ):
            hug.Group().cli  # noqa: B018
        self.assertNotIn("cli", dir(hug.Group()))
        if not (find_spec("_hug_dev") or find_spec("_hug_mcp")):
            with self.assertRaisesRegex(ImportError, r"hug\[mcp\]"):
                hug.MCP  # noqa: B018
        for use, said in (
            (lambda: hug.Group(provide={}), r"Group\(provide=\) needs hug-dev"),
            (lambda: hug.Group().stream, r"Group\.stream needs hug-dev"),
            (lambda: hug.Group().include(print, print), "needs hug-dev"),
        ):
            with self.assertRaisesRegex(ImportError, said + r".*hug\[dev\]"):
                use()
        for use, said in (
            (lambda: hug.Group(prefix="/a"), r"Group\(prefix=\) needs hug-http"),
            (lambda: hug.Group().get, r"Group\.get needs hug-http"),
            (lambda: hug.Group().include(hug.Group(), prefix="/a"), "needs hug-http"),
            (lambda: hug.TestClient, r"hug\.TestClient needs hug-http"),
        ):
            if not find_spec("_hug_http"):
                with self.assertRaisesRegex(ImportError, said + r".*hug\[http\]"):
                    use()
        result = subprocess.run(
            [sys.executable, "-I", "-m", "hug", "save", "a:b", "c.py"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual((result.returncode, result.stderr.count("\n")), (1, 1))
        self.assertIn("hug[cli]", result.stderr)

    def test_mixed_versions_stop(self):
        with self.assertRaisesRegex(ImportError, "matching versions"):
            hug._match("0.0.0")

    def test_names(self):
        self.assertIn("Range", dir(hug))
        with self.assertRaises(AttributeError):
            hug.get_everything  # noqa: B018
        # Full Hug adds its own names. Without it each one says what to install.
        if find_spec("_hug_dev"):
            self.assertTrue(callable(hug.post))
        else:
            for name in ("post", "table"):
                with self.assertRaisesRegex(ImportError, r'"hug\[dev\]"'):
                    getattr(hug, name)

    def test_an_interface_outside_hug(self):
        """It is written with public names only and repeats no rule."""
        folder = ROOT / "examples/outside_interface"
        text = (folder / "form.py").read_text("utf-8")
        self.assertNotIn("hug._", text)
        self.assertNotIn("_hug", text)
        source = """
import sys
sys.path.insert(0, sys.argv[1])
from form import ask
from wrapping import wrap
def play(*lines):
    lines, shown = list(lines), []
    def answer(text):
        shown.append(text)
        return lines.pop(0)
    result = ask(wrap, answer, shown.append)
    assert not lines
    return result, "\\n".join(shown)
result, shown = play("2", "", "", "")
assert result == 6, result
for text in ("How many to wrap. Must be at least 1 and at most 50. Not thirteen.",
             "Choose plain or gold.", "message is required when gift is true."):
    assert text in shown, shown
result, shown = play("99", "gold", "yes", "", "13", "Enjoy", "3")
assert result == 16 and "Write a gift message." in shown, (result, shown)
result, shown = play("40", "gold", "", "")
assert result is None and "200" not in shown, shown
"""
        self.assertEqual(fresh(source, str(folder)), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
