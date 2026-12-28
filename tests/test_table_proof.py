"""Bounded, explicitly projected records on a successful local form only."""

import unittest
from contextvars import copy_context

from hug._app_session import Session

import hug
from hug._table_proof import capture_table


class TableProof(unittest.TestCase):
    def test_snapshot_keeps_public_order_and_one_submission(self):
        row = {"item": "Cup", "units": 2, "available": True, "discount": None}
        hug.preview_table([row])
        with capture_table() as records:
            hug.preview_table([row])
            row["units"] = 0
            hug.preview_table([row])
            with capture_table() as nested:
                hug.preview_table([row])
        self.assertEqual(records["columns"], list(row))
        self.assertEqual(records["rows"], [["Cup", "2", "True", ""]])
        self.assertEqual(nested["rows"][0][1], "0")
        with capture_table() as empty:
            child = copy_context()
        child.run(hug.preview_table, [row])
        self.assertEqual(empty, {})

    def test_refuse_whole_preview_without_running_user_hooks(self):
        class Trap:
            def __str__(self):
                raise AssertionError("called str")

            def __repr__(self):
                raise AssertionError("called repr")

        for rows in (
            [],
            [{}],
            [{"item": 1}] * 101,
            [{str(i): i for i in range(17)}],
            [{"item": "A" * 100}] * 100,
            [{"item": "x" * 257}],
            [{"item": 1 << 4096}],
            [{"item": "a\nb"}],
            [{"item": Trap()}],
            [{Trap(): 1}],
            [{"item": 1}, {"other": 2}],
            [{"item": 1, "_hidden": 2}],
            [{"item": 1, "api_key": "private"}],
            [{"item": 1}, {"password": "private"}],
        ):
            with capture_table() as records:
                hug.preview_table(rows)
            self.assertEqual(records, {})

    def test_refuse_bad_caption(self):
        for caption in ("x" * 2049, "unsafe\033", "\ud800", object()):
            with capture_table() as records:
                hug.preview_table([{"a": 1}], caption=caption)
            self.assertEqual(records, {})

    def test_only_local_success_can_attach_records(self):
        class Prepared:
            status = "ok"
            value = "Total"

            def submit(self, inputs):
                hug.preview_table([{"item": "Cup"}], caption="Summary")
                return {"status": self.status, "value": self.value}

        prepared = Prepared()
        request = {"action": "submit", "id": "sales", "values": {}}
        for session in (Session(), Session(preview_tables=True, shared=True)):
            session.forms["sales"] = (prepared, {}, ())
            self.assertEqual(session.respond(request), {"result": "Total"})
        session = Session(preview_tables=True)
        session.forms["sales"] = (prepared, {}, ())
        session.protected = object()
        self.assertEqual(session._dispatch(request), {"result": "Total"})
        session.protected = None
        for prepared.status in ("invalid", "denied", "failed"):
            self.assertNotIn("records", session.respond(request))
        prepared.status = "ok"
        reply = session.respond(request)
        self.assertEqual(reply["result"], "Summary")
        self.assertEqual(reply["records"], {"columns": ["item"], "rows": [["Cup"]]})
        session.record_columns["sales"] = (["public"], set())
        prepared.value = [{"public": "Mug"}]
        self.assertEqual(session.respond(request)["records"]["rows"], [["Mug"]])
