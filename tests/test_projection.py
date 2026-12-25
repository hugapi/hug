"""Public values at the trusted Python result boundary (HOPE 317)."""

from __future__ import annotations

import inspect
import math
import unittest
from dataclasses import InitVar, dataclass, field
from typing import Any, ClassVar

from hug._projection import compile_result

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


class ProjectionTests(unittest.TestCase):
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
        for hint in (dict[str], dict[int, str], list[int, str], tuple[int, str]):
            with self.assertRaisesRegex(ValueError, "result"):
                compile_result(hint)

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
