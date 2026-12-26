"""Composed document refusals must not disclose a page or imply a write outcome."""

import re
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """from pathlib import Path
import hug


def identify(request) -> str:
    if request.authorization != "test visitor":
        raise PermissionError("provider-marker")
    return "actor-marker"


def save(note: str, *, _actor: str):
    if note.startswith("commit"):
        with Path("writes").open("a") as ledger:
            print("saved", file=ledger)
    raise PermissionError("writer-marker")


def history(*, _actor: str):
    if Path("closed").exists():
        raise PermissionError("reader-marker")
    return [{"text": "row-marker"}]


@hug.ui("/writer-marker", provide={"_actor": identify})
def standalone(note: str, *, _actor: str):
    save(note, _actor=_actor)


@hug.page("/records/{resource}", provide={"_actor": identify})
def home(resource: str, category: str, *, _actor: str):
    return hug.column(
        hug.heading("heading-marker"),
        hug.form(save),
        hug.table(history, columns=["text"]),
    )
"""
PATH = "/records/path-marker?category=query-marker"
BROWSER = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
ACTOR = {"Authorization": "test visitor"}


class DocumentDenial(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP)
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def visit(self, values=None, **headers):
        return request(self.host, values, path=PATH, **headers)

    def form(self):
        status, cookie, html = self.visit(**ACTOR, **BROWSER)
        self.assertEqual(status, 200)
        self.assertIn("row-marker", html)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        return {"_hug_csrf": token, "_hug_form": "save", "note": "draft-marker"}, {
            "Cookie": cookie.split(";")[0],
            **ACTOR,
        }

    def test_provider_reader_and_writer_share_one_neutral_document(self):
        status, cookie, denied = self.visit(**BROWSER)
        self.assertEqual((status, cookie), (403, None))
        self.assertIn("<h1>Access required</h1>", denied)
        self.assertIn("check the outcome before submitting again", denied)
        self.assertIn('href="">Open this page again</a>', denied)
        for marker in (
            "-marker",
            "_hug_csrf",
            "<form",
            "Nothing was submitted",
            "test visitor",
        ):
            self.assertNotIn(marker, denied)

        fields, session = self.form()
        refusal = (403, None, denied)
        self.assertEqual(self.visit(fields, **session, **BROWSER), refusal)
        ledger = self.root / "writes"
        self.assertFalse(ledger.exists())
        self.assertEqual(
            self.visit(dict(fields, note="commit-marker"), **session, **BROWSER),
            refusal,
        )
        self.assertEqual(ledger.read_text(), "saved\n")

        (self.root / "closed").touch()
        self.assertEqual(self.visit(**session, **BROWSER), refusal)
        self.assertEqual(
            self.visit(**session, **BROWSER, **{"X-Hug-Table": "history"}),
            (403, None, ""),
        )
        self.assertEqual(ledger.read_text(), "saved\n")

    def test_programmatic_fragments_and_invalid_sessions_stay_separate(self):
        for accept in (
            "*/*",
            "application/json",
            "text/html;q=0",
            "application/json,text/html",
        ):
            self.assertEqual(self.visit(Accept=accept), (403, None, ""))
        self.assertEqual(self.visit(), (403, None, ""))
        for extra in ({"X-Hug-Form": "save"}, {"X-Hug-Table": "history"}):
            self.assertEqual(self.visit(**BROWSER, **extra), (403, None, ""))

        fields, session = self.form()
        self.assertEqual(
            self.visit(fields, **session, **BROWSER, **{"X-Hug-Form": "save"}),
            (403, None, ""),
        )
        self.assertEqual(
            self.visit(fields, **session, Accept="application/json"), (403, None, "")
        )
        status, _, html = self.visit(
            dict(fields, _hug_csrf="invalid"), **session, **BROWSER
        )
        self.assertEqual(status, 403)
        self.assertIn("Form expired or invalid", html)
        self.assertNotIn("Access required", html)
        status, _, html = self.visit(
            fields, **session, **BROWSER, Origin="https://outside.invalid"
        )
        self.assertEqual(status, 403)
        self.assertNotIn("Access required", html)
        self.assertFalse((self.root / "writes").exists())

    def test_changed_scope_or_missing_action_offers_fresh_get_without_draft(self):
        fields, session = self.form()
        for path, key in (
            (PATH, "previous-marker"),
            ("/records/new-marker?category=query-marker", "save"),
        ):
            with self.subTest(path=path, key=key):
                values = dict(fields, _hug_form=key, note="commit-marker")
                status, cookie, html = request(
                    self.host, values, path=path, **session, **BROWSER
                )
                self.assertEqual((status, cookie), (409, None))
                self.assertIn("<h1>Form out of date</h1>", html)
                self.assertIn('href="">Open this page again</a>', html)
                for private in (
                    "-marker",
                    "test visitor",
                    fields["_hug_csrf"],
                    "<form",
                ):
                    self.assertNotIn(private, html)
                for extra in (
                    {},
                    {"Accept": "application/json"},
                    BROWSER | {"X-Hug-Form": key},
                ):
                    self.assertEqual(
                        request(self.host, values, path=path, **session, **extra),
                        (409, None, ""),
                    )
        self.assertFalse((self.root / "writes").exists())

    def test_standalone_handler_denial_never_assumes_a_write_outcome(self):
        path = "/writer-marker"
        status, cookie, form = request(self.host, path=path, **ACTOR)
        self.assertEqual(status, 200)
        headers = ACTOR | {"Cookie": cookie.split(";")[0]}
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', form)[1]
        fields = {"_hug_csrf": token, "note": "commit-marker"}
        status, cookie, html = request(
            self.host, fields, path=path, **headers, **BROWSER
        )
        self.assertEqual((status, cookie), (403, None))
        self.assertIn("<h1>Access required</h1>", html)
        self.assertIn("check the outcome before submitting again", html)
        self.assertEqual((self.root / "writes").read_text(), "saved\n")
        for private in (
            "-marker",
            "test visitor",
            token,
            "<form",
            "Nothing was submitted",
        ):
            self.assertNotIn(private, html)
        fields["note"] = "draft-marker"
        for extra in (
            {},
            {"Accept": "application/json"},
            BROWSER | {"X-Hug-Form": "save"},
        ):
            self.assertEqual(
                request(self.host, fields, path=path, **headers, **extra),
                (403, None, ""),
            )
