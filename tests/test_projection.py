"""Public values at the trusted Python result boundary (HOPE 317)."""

from __future__ import annotations

import inspect
import math
import unittest
from dataclasses import InitVar, dataclass, field, replace
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, ClassVar, Literal

from hug._projection import ProjectionError, compile_result

import hug
from hug import _native, _pages, _worker

SECRET = "canary-9a2f"


@dataclass
class Person:
    name: str
    _payroll_id: str
    organization: ClassVar[str] = SECRET
    initial: InitVar[str] = field(default=SECRET, kw_only=True)

    @property
    def details(self):
        raise AssertionError("Do not invoke properties")


@dataclass
class Employee(Person):
    salary: int


@dataclass(slots=True, frozen=True)
class Directory:
    items: list[Person]
    next_cursor: str | None
    _metadata: Any = SECRET


@dataclass
class Category:
    name: str
    children: list[Category] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Activity:
    task: Literal["Sand", "Polish"]
    quantity: Annotated[int, hug.Range(ge=0)]
    recorded: datetime
    _private: str = SECRET


@dataclass
class TimedActivity:
    name: str
    added_time: datetime = field(init=False)
    _private: str = field(init=False, default=SECRET)

    def __post_init__(self):
        self.added_time = datetime.now()


class ProjectionTests(unittest.TestCase):
    def test_calendar_and_wall_values_do_not_accept_instants(self):
        day, clock = compile_result(date), compile_result(time)
        self.assertEqual(day(date(2028, 2, 29)), "2028-02-29")
        self.assertEqual(clock(time(7, 5)), "07:05:00")
        with self.assertRaises(ProjectionError):
            day(datetime(2028, 2, 29))
        for value in (time(10, tzinfo=UTC), time(10, fold=1), "10:00"):
            with self.assertRaises(ProjectionError):
                clock(value)

    def setUp(self):
        self.employee = Employee("Ada", SECRET, 150)
        self.dynamic = compile_result(inspect.Signature.empty)

    def test_declared_page_items_narrow_subclasses_and_leave_storage_intact(self):
        directory = Directory([self.employee], None)
        expected = {"items": [{"name": "Ada"}], "next_cursor": None}
        self.assertEqual(compile_result(Directory)(directory), expected)
        self.assertEqual(self.dynamic(directory), expected)
        self.assertEqual(self.employee._payroll_id, SECRET)
        self.assertEqual(self.employee.salary, 150)
        self.assertEqual(self.dynamic(self.employee), {"name": "Ada", "salary": 150})

    def test_declared_shapes_follow_sequences_and_mappings(self):
        project = compile_result(dict[str, list[Person]])
        self.assertEqual(
            project({"page": [self.employee], "_internal": object()}),
            {"page": [{"name": "Ada"}]},
        )
        self.assertEqual(
            compile_result(tuple[Person, ...])((self.employee,)), [{"name": "Ada"}]
        )
        with self.assertRaisesRegex(ValueError, r"result\[0\]\[0\]"):
            project({"page": [{"name": "Ada", "salary": 150}]})

    def test_activity_rows_enforce_public_choices_bounds_and_aware_timestamps(self):
        row = Activity("Sand", 0, datetime(2026, 1, 1, tzinfo=UTC))
        expected = {
            "task": "Sand",
            "quantity": 0,
            "recorded": "2026-01-01T00:00:00+00:00",
        }
        for project in (compile_result(list[Activity]), self.dynamic):
            self.assertEqual(project([row]), [expected])
            for change, reason in (
                ({"task": SECRET}, "task: expected a declared text choice"),
                ({"task": "sand"}, "task: expected a declared text choice"),
                ({"quantity": -1}, "quantity: output guarantee failed"),
                ({"quantity": False}, "quantity: expected int"),
                ({"quantity": 2**63}, "quantity: expected a signed 64-bit integer"),
                (
                    {"recorded": row.recorded.replace(tzinfo=None)},
                    "recorded: expected an aware datetime",
                ),
            ):
                with self.assertRaisesRegex(
                    ProjectionError, r"result\[1\]\." + reason
                ) as error:
                    project([row, replace(row, **change)])
                self.assertNotIn(SECRET, str(error.exception))
            self.assertEqual(
                project([replace(row, task="Polish")])[0]["task"], "Polish"
            )

    def test_generated_timestamp_is_output_only_and_local_to_flutter(self):
        records = []

        def create(activity: TimedActivity):
            records.append(activity)

        def recent() -> list[TimedActivity]:
            return records

        def plan(fn, local=True):
            return _worker._handler(
                fn,
                _worker.resolved_signature(fn),
                "ui" if local else "serve",
                None,
                lambda v: v,
                local_form=local,
            )

        with _worker.planning():
            create_plan = plan(create)
            self.assertEqual([f[0] for f in create_plan[3]], ["activity.name"])
            read = _native.desktop_form(plan(recent))
            http = plan(recent, local=False)[0]
            self.assertEqual(read.submit({})["value"], [])
            result = _native.desktop_form(create_plan).submit({"activity.name": "Sand"})
            self.assertEqual(result["status"], "ok")
            (record,) = records
            expected = {"name": "Sand", "added_time": record.added_time.isoformat()}
            self.assertEqual(read.submit({})["value"], [expected])
            # A page promoted from the same form must still refresh its table.
            table = hug.table(recent, columns=["name"])
            build = _pages.describe(lambda: table, None, None, desktop=True)
            self.assertEqual(build()[2](None, 5, {})["items"], [expected])
            with self.assertRaisesRegex(
                ProjectionError, r"result\[0\]\.added_time: expected an aware datetime"
            ):
                http()
            record.added_time = datetime(2026, 1, 1, tzinfo=UTC)
            self.assertEqual(
                http(), [expected | {"added_time": "2026-01-01T00:00:00+00:00"}]
            )

    def test_choice_contract_refuses_unsafe_annotations_and_never_coerces(self):
        class Impostor(str):
            def __hash__(self):
                raise AssertionError("Must check type before looking up the value")

        self.assertEqual(compile_result(Literal[1])(1), 1)
        with self.assertRaises(ProjectionError):
            compile_result(Literal[1])(True)
        for hint in (Literal[SECRET, False], Literal["\ud800"]):
            with self.assertRaises(ProjectionError) as error:
                compile_result(hint)
            self.assertNotIn(SECRET, str(error.exception))
        project = compile_result(Literal["", "Café"] | None)
        for value in ("", "Café", None):
            self.assertEqual(project(value), value)
        for value in (Impostor("Café"), True, ["Café"], b""):
            with self.assertRaises(ProjectionError):
                project(value)

    def test_private_annotations_are_not_needed_at_runtime(self):
        @dataclass
        class Entry:
            name: str
            _metadata: UnavailableAtRuntime  # noqa: F821

        self.assertEqual(self.dynamic(Entry("Ada", SECRET)), {"name": "Ada"})

    def test_unannotated_result_recursively_filters_and_does_not_mutate(self):
        row = {"_secret": SECRET, "nested": ({"__private": SECRET, "ok": False},)}
        self.assertEqual(self.dynamic([row, row]), [{"nested": [{"ok": False}]}] * 2)
        self.assertEqual(row["_secret"], SECRET)
        self.assertEqual(self.dynamic({"_unsupported": object()}), {})

    def test_subclass_cannot_publish_a_private_slot_through_a_public_alias(self):
        @dataclass(slots=True)
        class Label:
            name: str
            _token: str

        class Aliased(Label):
            name = Label._token

        ordinary = Label("public", SECRET)
        self.assertEqual(self.dynamic(ordinary), {"name": "public"})
        value = Aliased("public", SECRET)
        for project in (
            self.dynamic,
            compile_result(Label),
            compile_result(Label, ["name"]),
        ):
            with self.assertRaisesRegex(
                ValueError, r"result\.name: aliased slot"
            ) as error:
                project(value)
            self.assertNotIn(SECRET, str(error.exception))

    def test_no_getters_or_repr_even_for_declared_fields(self):
        class SensitivePerson(Person):
            @property
            def name(self):
                raise AssertionError("getter ran")

            def __repr__(self):
                raise AssertionError("repr ran")

        with self.assertRaisesRegex(ValueError, r"result\.name"):
            compile_result(Person)(object.__new__(SensitivePerson))

        class Unknown:
            def __getattribute__(self, key):
                raise AssertionError("object access")

            def __repr__(self):
                raise AssertionError("repr ran")

        with self.assertRaisesRegex(ValueError, "result"):
            self.dynamic(Unknown())

    def test_recursive_shape_shared_children_and_cycles(self):
        child = Category("leaf")
        parent = Category("root", [child, child])
        project = compile_result(Category)
        child.children.append(parent)
        with self.assertRaisesRegex(
            ValueError, r"result\.children\[0\]\.children\[0\]: cycle"
        ):
            project(parent)
        child.children.clear()
        self.assertEqual(
            project(parent)["children"], [{"name": "leaf", "children": []}] * 2
        )
        loop = {}
        loop["child"] = loop
        with self.assertRaisesRegex(ValueError, r"result\[0\]: cycle"):
            self.dynamic(loop)

    def test_errors_identify_location_without_values_or_keys(self):
        for entry in (
            {42: SECRET},
            {SECRET: object()},
            {SECRET: math.inf},
            {SECRET: "\ud800"},
        ):
            with self.assertRaisesRegex(ValueError, r"result\[0\]\[0\]") as caught:
                self.dynamic([entry])
            self.assertNotIn(SECRET, str(caught.exception))

    def test_unsupported_fields_never_leave_a_partial_plan(self):
        @dataclass
        class File:
            name: str
            data: bytes

        for _ in range(2):
            with self.assertRaisesRegex(ValueError, r"result\.data"):
                self.dynamic(File("memo", b"unsupported"))

    def test_nesting_limit_precedes_recursion_error(self):
        value = []
        for _ in range(64):
            value = [value]
        with self.assertRaisesRegex(ValueError, "nesting"):
            self.dynamic(value)

    def test_invalid_container_annotations_are_rejected_at_compile_time(self):
        for hint in (dict[str], dict[int, str], list[int, str], tuple[..., int]):
            with self.assertRaisesRegex(ValueError, "result"):
                compile_result(hint)

    def test_fixed_tuples_project_each_position_and_require_exact_length(self):
        project = compile_result(tuple[int, str])
        self.assertEqual(project((2, "a")), [2, "a"])
        for value in ((2,), (2, "a", SECRET), [2, "a"]):
            with self.assertRaisesRegex(ValueError, "tuple of length 2"):
                project(value)
        with self.assertRaisesRegex(ValueError, r"result\[1\]"):
            project((2, 3))
        self.assertEqual(
            compile_result(tuple[int, Person])((1, self.employee)),
            [1, {"name": "Ada"}],
        )
        self.assertEqual(compile_result(tuple[()])(()), [])
        with self.assertRaisesRegex(ValueError, "length 0"):
            compile_result(tuple[()])((1,))

    def test_include_narrows_declared_records_and_freezes_the_selection(self):
        selected = ["name"]
        project = compile_result(list[Employee], include=selected)
        selected.append("salary")
        self.assertEqual(project([self.employee]), [{"name": "Ada"}])
        self.assertEqual(compile_result(Employee, include=[])(self.employee), {})
        self.assertEqual(
            compile_result(list[Employee], include=[])([self.employee]), [{}]
        )
        self.assertEqual(
            compile_result(Employee, include=("salary",))(self.employee),
            {"salary": 150},
        )
        self.assertEqual(
            compile_result(Employee)(self.employee), {"name": "Ada", "salary": 150}
        )

    def test_excluded_fields_are_neither_resolved_nor_read(self):
        @dataclass(slots=True)
        class Row:
            name: str
            metadata: UnavailableAtRuntime  # noqa: F821
            salary: int

        row = object.__new__(Row)
        row.name = "Ada"
        self.assertEqual(compile_result(Row, include=["name"])(row), {"name": "Ada"})

    def test_include_stops_at_the_top_level_even_for_a_recursive_class(self):
        tree = Category("root", [Category("leaf")])
        project = compile_result(list[Category], include=["children"])
        self.assertEqual(
            project([tree]), [{"children": [{"name": "leaf", "children": []}]}]
        )

    def test_include_rejects_unknown_private_or_unsupported_selections(self):
        for selection in (
            ["salary"],
            ["name", "name"],
            ["_payroll_id"],
            ["organization"],
            ["initial"],
            ["details"],
            [1],
            "name",
            {"name"},
            False,
        ):
            with self.assertRaisesRegex(ValueError, "include"):
                compile_result(Person, include=selection)
        for annotation in (
            inspect.Signature.empty,
            Any,
            int,
            list,
            list[Any],
            dict[str, Employee],
            tuple[Person, ...],
            list[list[Person]],
        ):
            with self.assertRaisesRegex(ValueError, "include"):
                compile_result(annotation, include=[])

    def test_scalar_contract(self):
        for value in (None, True, False, -(2**63), 2**63 - 1, 1.5, "", "α"):
            self.assertIs(self.dynamic(value), value)
            self.assertIs(compile_result(type(value))(value), value)
        for value in (2**63, -(2**63) - 1, math.nan, math.inf, b""):
            with self.assertRaisesRegex(ValueError, "result"):
                self.dynamic(value)
        for hint, value in ((int, True), (bool, 0), (str, None), (None, 0)):
            with self.assertRaisesRegex(ValueError, "result"):
                compile_result(hint)(value)


if __name__ == "__main__":
    unittest.main()
