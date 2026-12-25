"""Protected native pages must recheck both the account and the current page."""

import importlib.util
import unittest

import hug
from hug._async import AsyncBridge
from hug._pages import describe
from hug._worker import _handler

calls = []


def record(text: str, *, _actor):
    calls.append((_actor, text))


def public_record(text: str):
    calls.append(("public", text))


def rows(*, _actor):
    calls.append(("read", _actor))
    return [{"title": "desk", "_actor": _actor}]


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopGuard(unittest.TestCase):
    def setUp(self):
        from hug._desktop_guard import Account

        calls.clear()
        self.actor = "ada"
        self.writer = record
        self.readable = True

        def identify(request):
            if request.authorization != "Example local":
                raise PermissionError
            return self.actor

        def home(*, _actor):
            return hug.column(
                hug.form(self.writer),
                hug.table(rows, columns=["title"])
                if self.readable
                else hug.text("Unavailable"),
            )

        self.identify = identify
        self.bridge = self.enterContext(AsyncBridge())
        self.session = Account(identify, "Example local", self.bridge).open(home, {})
        tree = describe(
            home, self.bridge, _handler, desktop=True, session=self.session
        )(_actor=self.session.actor)
        form, table = tree[1]
        self.submit = form[2][0].submit
        self.read = table[2]

    def test_private_actor_supplied_by_provider_on_each_operation(self):
        self.assertEqual(self.submit({"text": "ok"})["status"], "ok")
        self.assertEqual(self.read(None, 10, {})["items"], [{"title": "desk"}])
        self.assertEqual(calls, [("ada", "ok"), ("read", "ada")])
        self.assertEqual(
            self.submit({"_actor": "lin", "text": "x"})["status"], "invalid"
        )
        self.assertEqual(len(calls), 2)

    def test_replaced_identity_closes_the_session(self):
        self.actor = "lin"
        self.assertEqual(self.submit({"text": "stop"})["status"], "denied")
        self.actor = "ada"
        with self.assertRaises(PermissionError):
            self.read(None, 10, {})
        self.assertFalse(calls)

    def test_replaced_action_and_removed_reader_are_ineligible(self):
        self.writer = public_record
        self.assertEqual(self.submit({"text": "stop"})["status"], "denied")
        self.assertFalse(calls)

    def test_read_after_removal_never_runs(self):
        self.readable = False
        with self.assertRaises(PermissionError):
            self.read(None, 10, {})
        self.assertFalse(calls)

    def test_result_discarded_when_identity_changes_during_read(self):
        def slow():
            self.actor = "lin"
            return "previous account"

        with self.assertRaises(PermissionError):
            self.session.read(slow)
