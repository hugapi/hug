"""Run the native desktop form bridge without a display or a web server."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal

from hug._async import AsyncBridge

import hug
from hug import _native, _worker


@dataclass
class Parcel:
    quantity: int
    address: str


@dataclass
class Receipt:
    _internal: str
    rows: list[dict]


class DesktopBinding(unittest.TestCase):
    def handler(self, function):
        return _worker._handler(
            function,
            _worker.resolved_signature(function),
            "ui",
            None,
            self.enterContext(AsyncBridge()),
        )

    def test_check_fields_before_any_action_and_submit_once(self):
        calls = []

        def send(
            parcel: Parcel,
            email: Annotated[str, hug.Email()],
            note: Annotated[str, hug.NonEmpty(), hug.TextArea(rows=4)],
            service: Literal["standard", "express"] = "standard",
            international: bool = True,
        ):
            calls.append((parcel, email, note, service, international))
            return parcel.quantity * (4.5 if international else 1.25)

        form = _native.desktop_form(self.handler(send))
        fields = {
            "parcel.quantity": "10",
            "parcel.address": "Main St",
            "email": "a@example.org",
            "note": "first\nsecond",
        }
        wrong = fields | {
            "parcel.quantity": "",
            "email": "bad",
            "note": " ",
            "service": "eco",
        }
        issue = form.submit(wrong)
        self.assertEqual(issue["status"], "invalid")
        self.assertEqual(
            set(issue["errors"]), {"parcel.quantity", "email", "note", "service"}
        )
        self.assertEqual(
            issue["codes"],
            {
                "parcel.quantity": "required",
                "email": "invalid_email",
                "note": "empty",
                "service": "invalid_choice",
            },
        )
        self.assertEqual(form.submit(wrong, validate_only=True), issue)
        self.assertEqual(
            form.submit(fields, validate_only=True), {"status": "ok", "value": None}
        )
        self.assertEqual(calls, [])
        self.assertEqual(form.submit(fields), {"status": "ok", "value": 12.5})
        self.assertEqual(
            calls,
            [
                (
                    Parcel(10, "Main St"),
                    fields["email"],
                    fields["note"],
                    "standard",
                    False,
                )
            ],
        )

    def test_first_correction_and_code_stay_paired(self):
        # Exercise the bridge directly with two checks on the same field.
        fields = [
            ("value", kind, [], None, False, False, True) for kind in ("int", "float")
        ]
        form = _native.desktop_form((self.fail, "check", "", fields))
        self.assertEqual(
            form.submit({"value": "invalid"}),
            {
                "status": "invalid",
                "errors": {"value": "value must be an integer."},
                "codes": {"value": "invalid_integer"},
            },
        )

    def test_null_empty_and_repeated_form_values(self):
        calls = []

        def labels(tags: list[str], title: str | None = None):
            calls.append((tags, title))
            return [tags, title]

        prepared = _native.prepare_form(self.handler(labels))

        def submit(**fields):
            return _native.desktop_submit(prepared, fields)

        for wrong in (
            {"tags": ["one"]},
            {"tags": ["one"], "_hug_null.title": "false"},
            {"tags": ["one"] * 129, "title": ""},
            {"tags": [3], "title": ""},
            {"tags": [], "title": ["bad"]},
            {"tags": [], "title": "", "_actor": "forged"},
            {"tags": [], "title": "", "_hug_edit": "add:tags"},
            {"_hug_list.tags": "false", "title": ""},
        ):
            with self.subTest(wrong=wrong):
                result = submit(**wrong)
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["codes"].keys(), result["errors"].keys())
        self.assertEqual(submit(tags=[3])["codes"], {"tags": "invalid_string_list"})
        self.assertEqual(submit(tags=[], title=["bad"])["codes"], {"": "invalid_form"})
        self.assertEqual(calls, [])
        self.assertEqual(submit(tags="one", title="")["value"], [["one"], ""])
        self.assertEqual(
            submit(tags=[], title="draft", **{"_hug_null.title": "true"})["value"],
            [[], None],
        )
        self.assertEqual(
            submit(title="name", **{"_hug_list.tags": "true"})["value"], [[], "name"]
        )
        labels_in_order = ["b", "", "b", "a"]
        self.assertEqual(
            submit(tags=labels_in_order, title="x")["value"], [labels_in_order, "x"]
        )
        self.assertEqual(len(calls), 4)

    def test_async_projection_keeps_data_types_and_hides_private_fields(self):
        async def report(day: date) -> Receipt:
            return Receipt(
                "private detail",
                [
                    {
                        "day": day.isoformat(),
                        "paid": True,
                        "units": 2**55 + 1,
                        "amount": 5.0,
                        "note": None,
                    }
                ],
            )

        form = _native.desktop_form(self.handler(report))
        self.assertEqual(form.submit({"day": "2025-02-29"})["status"], "invalid")
        # Like the desktop UI, prepare on the main thread and submit off it.
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(form.submit, {"day": "2024-02-29"}).result(timeout=5)
        self.assertEqual(
            result,
            {
                "status": "ok",
                "value": {
                    "rows": [
                        {
                            "day": "2024-02-29",
                            "paid": True,
                            "units": 2**55 + 1,
                            "amount": 5.0,
                            "note": None,
                        }
                    ]
                },
            },
        )
        row = result["value"]["rows"][0]
        self.assertIs(row["paid"], True)
        self.assertIs(type(row["amount"]), float)
        self.assertIs(type(row["units"]), int)

    def test_failures_never_publish_exception_text_or_replay(self):
        calls = []

        def check(code: str):
            calls.append(code)
            if code == "correct":
                raise hug.InputError("code", "Choose another code.")
            if code == "unknown":
                raise hug.InputError("_internal", "private")
            if code == "busy":
                raise hug.Busy
            if code == "denied":
                raise PermissionError("private")
            if code == "projection":
                return object()
            raise ValueError("private")

        prepared = _native.prepare_form(self.handler(check))
        cases = {
            "correct": {
                "status": "invalid",
                "errors": {"code": "Choose another code."},
                "codes": {"code": "input_error"},
            },
            "unknown": {"status": "failed"},
            "busy": {"status": "busy"},
            "denied": {"status": "denied"},
            "projection": {"status": "failed"},
            "other": {"status": "failed"},
        }
        for code, expected in cases.items():
            self.assertEqual(
                _native.desktop_submit(prepared, {"code": code}, validate_only=True)[
                    "status"
                ],
                "ok",
            )
            self.assertEqual(_native.desktop_submit(prepared, {"code": code}), expected)
        self.assertEqual(calls, list(cases))

    def test_exact_file_bytes_and_shared_binding_without_metadata(self):
        calls = []

        def upload(data: Annotated[bytes, hug.File(max_bytes=4)], /, copies: int = 1):
            calls.append((data, copies))
            return len(data) * copies

        form = _native.desktop_form(self.handler(upload))
        for fields in (
            {},
            {"data": "private/path.png"},
            {"data": bytearray(b"data")},
            {"data": b"data", "filename": "private/path.png"},
            {"data": b"data", "copies": b"2"},
            {"data": b"data", "copies": "invalid"},
        ):
            outcome = form.submit(fields)
            self.assertEqual(outcome["status"], "invalid")
            self.assertNotIn("private/path", str(outcome))
        self.assertEqual(
            form.submit({"data": b"excess"}),
            {
                "status": "invalid",
                "errors": {"data": "Choose a file of at most 4 bytes."},
                "codes": {"data": "file_too_large"},
            },
        )
        fields = {"data": b"\xff\x00\nZ", "copies": "2"}
        self.assertEqual(
            form.submit(fields, validate_only=True), {"status": "ok", "value": None}
        )
        self.assertEqual(calls, [])
        self.assertEqual(form.submit(fields), {"status": "ok", "value": 8})
        self.assertEqual(form.submit({"data": b""}), {"status": "ok", "value": 0})
        self.assertEqual(form.submit({})["status"], "invalid")
        self.assertEqual(calls, [(fields["data"], 2), (b"", 1)])

    def test_multiple_uploads_and_private_inputs_cannot_be_bound(self):
        def unexpected(*args, **kwargs):
            raise AssertionError

        upload = ("first", "file", ["8", ""], None, False, False, True)
        for plan in (
            (unexpected, "files", "", [upload, ("second", *upload[1:])]),
            (
                unexpected,
                "files",
                "",
                [upload, ("tags", "strings", [], None, False, False, True)],
            ),
            (
                unexpected,
                "files",
                "",
                [upload, ("book.id", "int", [], None, False, False, True)],
            ),
            (
                unexpected,
                "unsafe",
                "",
                [("_actor", "str", [], None, False, False, True)],
            ),
            (
                unexpected,
                "unsafe",
                "",
                [("owner._actor", "str", [], None, False, False, True)],
            ),
        ):
            with self.assertRaises(_native.PlanError):
                _native.desktop_form(plan)
            prepared = _native.prepare_form(plan)
            with self.assertRaises(_native.PlanError):
                _native.desktop_submit(prepared, {})

    def test_prepared_page_action_never_inherits_or_accepts_an_actor(self):
        from hug._providers import protected_form

        calls = []

        def guarded(*, _actor):
            calls.append(_actor)

        # Even an existing guarded browser adapter receives no identity.
        # Desktop page selection must separately reject this configuration.
        prepared = _native.prepare_form((protected_form(guarded), "guarded", "", []))
        self.assertEqual(_native.desktop_submit(prepared, {}), {"status": "denied"})
        forged = _native.desktop_submit(prepared, {"_actor": "ada"})
        self.assertEqual(forged["status"], "invalid")
        self.assertEqual(calls, [])
