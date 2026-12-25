"""Guarded pages can place one ordinary Python operation on different records."""

import importlib.util
import io
import os
import time
import unittest
from contextlib import redirect_stderr
from functools import partial
from typing import Annotated
from unittest.mock import patch

import hug
from hug._pages import describe
from hug._worker import _handler

books = {}
calls = []
PRIVATE = "private-volume"
ACTOR = "local-editor"


def rename(title: Annotated[str, hug.NonEmpty()], *, _book_id, _actor):
    if title == "fail":
        raise ValueError(f"{_book_id} {_actor}")
    calls.append(("write", _book_id, _actor, title))
    books[_book_id] = title


def titles(*, _book_id, _actor):
    if _book_id not in books:
        raise LookupError(f"{_book_id} {_actor}")
    calls.append(("read", _book_id, _actor))
    return [{"title": books[_book_id], "_id": _book_id, "_actor": _actor}]


def malformed(*, _book_id=PRIVATE):
    raise AssertionError("Invalid binding cannot be called")


def editor(book_id, key="desk"):
    write = partial(rename, _book_id=book_id)
    read = partial(titles, _book_id=book_id)
    form = hug.form(
        write, key=key, clear_on_success=["title"], focus_on_success="title"
    )
    table = hug.table(
        read, key=key + "_titles", columns=["title"], refresh_on=form.success
    )
    # Editing a partial afterwards must not retarget an existing placement.
    write.keywords["_book_id"] = read.keywords["_book_id"] = "discarded"
    return hug.column(form, table)


def book(number: int, *, _actor):
    return editor(number)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopBound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt, QThreadPool
        from PySide6.QtTest import QTest

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.widgets = QtWidgets
        cls.pool = QThreadPool.globalInstance()
        cls.keys = QTest
        cls.qt = Qt

    def setUp(self):
        calls.clear()
        books.clear()
        books.update({7: "Seven", "7": "String", PRIVATE: "Desk copy"})
        self.current = ACTOR
        self.selection = 7
        self.account = self.sign_in()
        self.addCleanup(self.pool.waitForDone, 5000)

    def sign_in(self):
        from hug._desktop_guard import Account

        def identify(request):
            if request.authorization != "Example" or self.current is None:
                raise PermissionError
            return self.current

        account = Account(identify, "Example", lambda result: result)
        self.addCleanup(account.close)
        return account

    def home(self, *, _actor):
        return editor(self.selection)

    def open(self, factory, **args):
        session = self.account.open(factory, args)
        return describe(
            factory, self.account.await_result, _handler, desktop=True, session=session
        )(_actor=session.actor)[1]

    def until(self, condition):
        end = time.monotonic() + 5
        while not condition():
            if time.monotonic() >= end:
                self.fail("Timed out waiting for the native table")
            self.keys.qWait(10)

    def test_keyboard_save_refreshes_only_its_own_placement_once(self):
        from hug._desktop_page import build_page

        def shelf(*, _actor):
            return hug.row(editor(7, "loan"), editor(PRIVATE, "returns"))

        form = build_page(
            shelf, self.account.await_result, session=self.account.open(shelf, {})
        )
        self.addCleanup(form.deleteLater)
        self.addCleanup(form.close)
        form.show()
        form.activateWindow()
        loan, returns = form.findChildren(self.widgets.QTableWidget)
        first, second = form.findChildren(self.widgets.QLineEdit, "title")
        self.until(lambda: loan.rowCount() and returns.rowCount())
        self.assertEqual(loan.item(0, 0).text(), "Seven")
        self.assertEqual(returns.item(0, 0).text(), "Desk copy")
        self.assertEqual(len(calls), 2)
        calls.clear()
        first.setText("Still editing")
        second.setFocus()
        self.keys.keyClicks(second, "New title")
        self.keys.keyClick(second, self.qt.Key.Key_Return)
        self.until(
            lambda: returns.item(0, 0) and returns.item(0, 0).text() == "New title"
        )
        self.assertEqual(
            calls, [("write", PRIVATE, ACTOR, "New title"), ("read", PRIVATE, ACTOR)]
        )
        self.assertEqual(first.text(), "Still editing")
        self.assertTrue(second.hasFocus())
        self.assertEqual(second.text(), "")
        self.assertEqual(loan.item(0, 0).text(), "Seven")

    def test_same_key_different_pages_and_types_remain_distinct(self):
        self.selection = "7"
        first, left = self.open(book, number=7)
        second, right = self.open(self.home)
        self.assertEqual(first[1], second[1])
        for form, title in ((second, "String edition"), (first, "Numeric edition")):
            submit = form[2][0].submit
            self.assertEqual(
                submit({"title": title}, validate_only=True)["status"], "ok"
            )
            self.assertEqual(submit({"title": title})["status"], "ok")
        self.assertEqual(left[2](None, 1, {})["items"], [{"title": "Numeric edition"}])
        self.assertEqual(right[2](None, 1, {})["items"], [{"title": "String edition"}])
        self.assertEqual([item[1] for item in calls], ["7", 7, 7, "7"])

    def test_changed_record_or_type_retires_old_actions_and_readers(self):
        for changed in (8, "7"):
            with self.subTest(changed=changed):
                self.account = self.sign_in()
                self.selection = 7
                form, table = self.open(self.home)
                self.selection = changed
                self.assertEqual(
                    form[2][0].submit({"title": "stale"}), {"status": "denied"}
                )
                self.selection = 7
                with self.assertRaises(PermissionError):
                    table[2](None, 1, {})
        self.assertFalse(calls)

    def test_provider_revocation_on_read_closes_all_pages(self):
        form, _ = self.open(book, number=7)
        _, table = self.open(self.home)
        self.current = None
        with self.assertRaises(PermissionError):
            table[2](None, 1, {})
        self.current = ACTOR
        self.assertEqual(form[2][0].submit({"title": "stale"}), {"status": "denied"})
        self.assertFalse(calls)

    def test_remapped_reader_alone_retires_the_linked_form(self):
        def home(*, _actor):
            edit = hug.form(partial(rename, _book_id=7))
            return hug.column(
                edit,
                hug.table(
                    partial(titles, _book_id=self.selection),
                    columns=["title"],
                    refresh_on=edit.success,
                ),
            )

        form, table = self.open(home)
        self.selection = "7"
        with self.assertRaises(PermissionError):
            table[2](None, 1, {})
        self.selection = 7
        self.assertEqual(form[2][0].submit({"title": "stale"}), {"status": "denied"})
        self.assertFalse(calls)

    def test_public_plan_and_failure_messages_exclude_binding_data(self):
        self.selection = PRIVATE
        form, table = self.open(self.home)
        self.assertEqual([field[0] for field in form[2][3]], ["title"])
        self.assertEqual(form[8], {})
        submit = form[2][0].submit
        errors = io.StringIO()
        with redirect_stderr(errors):
            for name in ("_book_id", "_actor"):
                result = submit({"title": "extra", name: "replacement"})
                self.assertEqual(result["status"], "invalid")
                self.assertNotIn("replacement", str(result))
            failed = submit({"title": "fail"})
            self.assertEqual(failed, {"status": "failed"})
            del books[PRIVATE]
            with self.assertRaisesRegex(RuntimeError, "^Bound reader failed$") as error:
                table[2](None, 1, {})
        for hidden in (ACTOR, PRIVATE):
            self.assertNotIn(
                hidden,
                repr((form, table, failed, str(error.exception), errors.getvalue())),
            )
        self.assertFalse(calls)

    def test_public_or_invalid_bindings_are_rejected_before_execution(self):
        with self.assertRaisesRegex(ValueError, "guarded page"):
            describe(lambda: editor(7), lambda value: value, _handler, desktop=True)()
        for component in (hug.form, hug.table):
            with self.subTest(component=component):

                def invalid(*, _actor, component=component):
                    return component(partial(malformed, _book_id=PRIVATE))

                with self.assertRaisesRegex(
                    ValueError, "required private keyword-only"
                ):
                    self.open(invalid)
        self.assertFalse(calls)
