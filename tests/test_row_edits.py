"""Correction links prefill public controls without granting permission."""

import unittest

import hug
from hug._components import flatten_with_events


def revise(entry: int, revision: int, amount: int, *, _actor):
    raise AssertionError("Page description invoked the writer")


def rows():
    raise AssertionError("Page description invoked the reader")


class RowEdits(unittest.TestCase):
    def setUp(self):
        self.form = hug.form(revise)
        self.fields = {"amount": "units"}
        self.columns = ["units", "entry", "revision"]

    def mapping(self):
        return self.form.from_row(
            identity="entry", revision="revision", fields=self.fields
        )

    def test_link_uses_exact_placement_and_an_immutable_copy(self):
        form = hug.form(revise, key="correction")
        edit = form.from_row(identity="entry", revision="revision", fields=self.fields)
        self.fields["amount"] = "_private"
        table = hug.table(rows, columns=self.columns, edit=edit)
        _, events = flatten_with_events(hug.column(table, hug.row(form, key="desk")))
        self.assertEqual(events[table.edit.target], "desk.correction")
        self.assertEqual(table.edit.fields, (("amount", "units"),))
        with self.assertRaisesRegex(ValueError, "outside this page"):
            flatten_with_events(hug.column(table, self.form))

    def test_private_missing_duplicate_or_locked_inputs_refused(self):
        for fields in (
            {},
            {"_actor": "units"},
            {"amount": "_secret"},
            {"other": "units"},
            {"entry": "units"},
            {"amount": "revision"},
            {"amount": "entry"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.fields = fields
                self.mapping()
        for name in ("revision", "entry", "units"):
            self.fields = {"amount": "units"}
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "displayed columns"),
            ):
                hug.table(
                    rows,
                    columns=[c for c in self.columns if c != name],
                    edit=self.mapping(),
                )

    def test_destructive_or_implicit_links_refused(self):
        with self.assertRaises(TypeError):
            hug.table(rows, columns=self.columns, edit=self.form)
        self.form = hug.form(revise, button="Erase", destructive=True)
        with self.assertRaisesRegex(ValueError, "non-destructive"):
            self.mapping()
