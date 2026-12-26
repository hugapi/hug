"""Review, save and reverse library forms through the installed studio service."""

import json
import re
import sys
import unittest
from pathlib import Path
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "research/acceptance")]
from library_explorer_fixture import build, snapshot
from test_actor_runtime import AUTH
from test_insert_runtime import APP
from test_runtime import HUG, Project, api, request, server

NEW = {
    "kind": "new",
    "path": "app.py",
    "page": "home",
    "title": "Shipping desk",
    "route": "/",
}
SHIPPING = "parcel_ledger.calculate_shipping"
TYPES = {"weight": "float", "international": "bool"}


class LibraryForms(Project):
    def setUp(self):
        super().setUp()
        self.fixture = build(self.project)
        self.root = self.fixture.source
        self.app = self.root / "app.py"

    def tearDown(self):
        self.assertEqual(self.fixture.imports() + self.fixture.calls(), [])
        self.assertFalse((self.root / "imported").exists())

    def start(self, target=SHIPPING, types=TYPES, *, application=None):
        flags = ["--library-root", str(self.root)] if application else ["--library"]
        self.url = self.enterContext(
            server(
                application or self.root,
                HUG,
                "design",
                "--web",
                *flags,
                target,
                "--no-open",
                python=sys.executable,
            )
        )
        catalog = api(self.url, "library")
        self.assertEqual(f"{catalog['module']}.{catalog['selected']}", target)
        return {
            "module": catalog["module"],
            "name": catalog["selected"],
            "revision": catalog["revision"],
            "types": types,
            "action": "estimate",
            "binding": "calculator",
            "button": "Calculate price",
            "destination": NEW,
        }

    def guarded(self):
        self.app.write_bytes(APP)
        (self.root / "auth.py").write_bytes(AUTH)
        draft = self.start()
        pages = api(self.url, "librarypages")["pages"]
        self.assertEqual(
            {(p["page"], p["route"], p["guarded"]) for p in pages},
            {("quotes", "/shipping", False), ("home", "/", True)},
        )
        home = next(p for p in pages if p["page"] == "home")
        place = next(
            gap
            for gap in home["placements"]
            if gap["parent"] == [] and gap["index"] == 1
        )
        self.assertTrue(place["label"])
        draft["destination"] = {
            "kind": "insert",
            "path": home["path"],
            "page": home["page"],
            "parent": place["parent"],
            "index": place["index"],
        }
        return draft

    def review(self, draft):
        before = snapshot(self.root)
        proposal = api(self.url, "libraryform", mode="review", **draft)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual((proposal["file"], proposal["page"]), ("app.py", "home"))
        self.assertIn(draft["button"], proposal["html"])
        self.assertNotIn("<form", proposal["html"])
        self.assertNotIn(json.dumps(str(self.root))[1:-1], json.dumps(proposal))
        self.assertNotIn("private-canary", json.dumps(proposal))
        self.assertIn("import", " ".join(proposal["review"]).lower())
        self.assertIn("hug.library.bind(", proposal["diff"])
        consent = draft | {
            "mode": "save",
            "acknowledged": True,
            "digest": proposal["digest"],
        }
        return proposal, consent

    def reverse(self, saved):
        before = snapshot(self.root)
        token = saved["reverse"]
        review = api(self.url, "libraryundo", token=token)
        self.assertEqual((review["file"], review["page"]), ("app.py", "home"))
        self.assertTrue(review["review"])
        self.assertIn("hug.library.bind(", review["diff"])
        consent = {"token": token, "digest": review["digest"]}
        api(self.url, "libraryundo", **consent, acknowledged=False, status=409)
        self.assertEqual(snapshot(self.root), before)
        saved = api(self.url, "libraryundo", **consent, acknowledged=True)
        self.assertNotEqual(token, saved["reverse"])
        api(self.url, "libraryundo", token=token, status=409)
        return saved

    def test_nested_reexport_creates_only_the_reviewed_page_then_undo_and_redo(self):
        before = snapshot(self.root)
        draft = self.start()
        self.assertEqual(api(self.url, "librarypages")["pages"], [])
        proposal, consent = self.review(draft)
        summary = " ".join(proposal["review"])
        self.assertIn(SHIPPING, summary)
        self.assertIn("parcel_ledger.rates.parcel.quote", summary)
        self.assertIn("no access", summary.lower())
        self.assertIn("Weight", proposal["html"])
        self.assertIn("International", proposal["html"])
        self.assertIn("Shipping desk", proposal["html"])
        for invalid in (
            {"acknowledged": False},
            {"digest": "different"},
            {"button": "Changed"},
            {"types": TYPES | {"weight": "int"}},
            {"destination": NEW | {"route": "/changed"}},
        ):
            with self.subTest(change=invalid):
                api(self.url, "libraryform", **(consent | invalid), status=409)
                self.assertEqual(snapshot(self.root), before)
        saved = api(self.url, "libraryform", **consent)
        self.assertEqual((saved["file"], saved["page"]), ("app.py", "home"))
        reviewed = "".join(
            line[1:]
            for line in proposal["diff"].splitlines(keepends=True)
            if line.startswith("+") and not line.startswith("+++")
        ).encode()
        self.assertIn(b"from parcel_ledger import calculate_shipping\n", reviewed)
        self.assertNotIn(b"from parcel_ledger.rates", reviewed)
        self.assertIn(
            b"estimate = hug.library.bind(calculate_shipping, weight=float, international=bool)",
            reviewed,
        )
        self.assertIn(
            b'calculator = hug.form(estimate, button="Calculate price")', reviewed
        )
        self.assertEqual(snapshot(self.root), before | {"app.py": reviewed})
        [page] = api(self.url, "librarypages")["pages"]
        self.assertEqual(
            (page["page"], page["route"], page["guarded"]), ("home", "/", False)
        )
        undo = self.reverse(saved)
        self.assertEqual(snapshot(self.root), before)
        self.reverse(undo)
        self.assertEqual(snapshot(self.root), before | {"app.py": reviewed})

    def app_session(self):
        return server(
            self.root,
            HUG,
            "design",
            "--web",
            "app.py:home",
            "--no-open",
            python=sys.executable,
        )

    def reopen(self):
        url = self.enterContext(self.app_session())
        model = api(url, "open", target=0)
        return (
            url,
            {"revision": model["revision"], "target": 0},
            model["page"]["root"]["children"][-1]["library_target"],
        )

    def test_reopened_run_rechecks_nested_definition_before_import(self):
        _, consent = self.review(self.start())
        api(self.url, "libraryform", **consent)
        url, choice, target = self.reopen()
        self.assertEqual(target, SHIPPING)
        proposal = api(url, "runreview", surface="web", **choice)
        self.assertIn("parcel_ledger.rates.parcel.quote", proposal["libraries"][0])
        definition = self.root / "parcel_ledger" / "rates" / "parcel.py"
        definition.write_bytes(definition.read_bytes() + b"\n# changed after review\n")
        api(url, "run", approval=proposal["approval"], trust=True, status=409, **choice)

    def check_moved_definition(self, draft):
        _, consent = self.review(draft)
        api(self.url, "libraryform", **consent)
        package = self.fixture.package
        definition = (package / "rates/parcel.py").rename(package / "rates/express.py")
        export = package / "__init__.py"
        export.write_bytes(
            export.read_bytes().replace(b".rates.parcel", b".rates.express")
        )
        original = definition.read_bytes()
        signature = b"weight, international=False"
        self.assertIn(signature, original)

        # A fresh review can accept an unchanged contract at a new origin.
        # An integer default fits the explicit float binding. It cannot
        # supply an explicit bool, even though bool subclasses int in Python.
        for parameters, compatible in (
            (signature, True),
            (b"weight=1, international=True", True),
            (b"weight, international=False, *, surcharge=0", False),
            (b"weight: int, international=False", False),
            (b"weight, worldwide=False", False),
            (b"weight, international=1", False),
            (b"weight, international: bool = 1", False),
            (b"weight, international: bool = None", False),
            (b"weight, international=None", False),
        ):
            with self.subTest(parameters=parameters):
                changed = original.replace(signature, parameters)
                if b"worldwide" in parameters:
                    changed = changed.replace(b"international", b"worldwide")
                definition.write_bytes(changed)
                before = snapshot(self.root)
                # Use a new process and its current revision. A stale edit
                # token alone must not account for a refused Run review.
                with self.app_session() as url:
                    model = api(url, "open", target=0)
                    for surface in ("native", "web"):
                        review = api(
                            url,
                            "runreview",
                            target=0,
                            revision=model["revision"],
                            surface=surface,
                            status=200 if compatible else 409,
                        )
                        if compatible:
                            [label] = review["libraries"]
                            self.assertIn(SHIPPING, label)
                            self.assertIn("parcel_ledger.rates.express.quote", label)
                        else:
                            self.assertIn(SHIPPING, json.loads(review)["error"])
                    self.assertEqual(api(url, "runstatus"), {"running": False})
                self.assertEqual(snapshot(self.root), before)
                self.assertEqual(self.fixture.imports() + self.fixture.calls(), [])

    def test_reopened_public_form_rechecks_a_relocated_library_signature(self):
        self.check_moved_definition(self.start())

    def test_reopened_guarded_form_rechecks_a_relocated_library_signature(self):
        self.check_moved_definition(self.guarded())

    def test_reopened_standard_library_run_identifies_the_same_source(self):
        _, consent = self.review(self.start("calendar.isleap", {"year": "int"}))
        api(self.url, "libraryform", **consent)
        url, choice, target = self.reopen()
        self.assertEqual(target, "calendar.isleap")
        for surface in ("native", "web"):
            proposal = api(url, "runreview", surface=surface, **choice)
            self.assertEqual(proposal["libraries"], ["calendar.isleap (stdlib)"])

    def test_saved_calendar_form_runs_only_after_review_and_explicit_submission(self):
        _, consent = self.review(self.start("calendar.isleap", {"year": "int"}))
        api(self.url, "libraryform", **consent)
        saved = self.app.read_bytes()
        url, choice, _ = self.reopen()
        review = api(url, "runreview", surface="web", **choice)
        run = api(url, "run", approval=review["approval"], trust=True, **choice)
        try:
            app = urlsplit(run["url"])
            for path in ("/isleap", "/estimate"):
                request(app, path, status=404)
            html, cookie = request(app)
            self.assertNotIn("<pre>", html)
            fields = dict(
                re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
            )
            self.assertIn("_hug_form", fields)
            self.assertIn("_hug_csrf", fields)
            headers = {
                "Cookie": cookie.split(";")[0],
                "Content-Type": "application/x-www-form-urlencoded",
            }
            request(app, "/", urlencode(fields | {"year": "2024"}), headers, status=303)
            result, _ = request(app, headers={"Cookie": headers["Cookie"]})
            self.assertIn("<pre>true</pre>", result)
        finally:
            api(url, "stop", id=run["id"])
        self.assertEqual(self.app.read_bytes(), saved)

    def test_guarded_insert_preserves_the_provider_comments_and_public_sibling(self):
        draft = self.guarded()
        before = snapshot(self.root)
        review, consent = self.review(draft)
        warning = " ".join(review["review"])
        self.assertIn("auth.identify", warning)
        self.assertIn("no account", warning)
        self.assertNotIn("no access guard", warning)
        self.assertNotIn("_actor", review["html"])
        saved = api(self.url, "libraryform", **consent)
        expected = (
            APP.replace(
                b"from auth import identify\n",
                b"from auth import identify\nfrom parcel_ledger import calculate_shipping\n\n"
                b"estimate = hug.library.bind(calculate_shipping, weight=float, international=bool)\n",
            )
            .replace(
                b"def home(*, _actor):\n",
                b'def home(*, _actor):\n    calculator = hug.form(estimate, button="Calculate price")\n',
            )
            .replace(
                b'        hug.text("Only',
                b'        calculator,\n        hug.text("Only',
            )
        )
        self.assertEqual(snapshot(self.root), before | {"app.py": expected})
        undo = self.reverse(saved)
        self.assertEqual(snapshot(self.root), before)
        self.reverse(undo)
        self.assertEqual(snapshot(self.root), before | {"app.py": expected})

    def test_guarded_insert_rechecks_the_page_and_its_provider(self):
        draft = self.guarded()
        for path in (self.root / "auth.py", self.app):
            with self.subTest(path=path.name):
                _, consent = self.review(draft)
                original = path.read_bytes()
                path.write_bytes(original + b"\n# Edited outside studio\n")
                before = snapshot(self.root)
                api(self.url, "libraryform", **consent, status=409)
                self.assertEqual(snapshot(self.root), before)
                path.write_bytes(original)

    def test_reexport_rechecks_its_definition_before_save_and_undo(self):
        draft = self.start()
        _, consent = self.review(draft)
        definition = self.fixture.package / "rates/parcel.py"
        original = definition.read_bytes()
        changed = original.replace(b"weight *", b"2 * weight *")
        self.assertNotEqual(original, changed)
        definition.write_bytes(changed)
        before = snapshot(self.root)
        api(self.url, "libraryform", **consent, status=409)
        self.assertEqual(snapshot(self.root), before)
        definition.write_bytes(original)
        draft["revision"] = api(self.url, "library")["revision"]
        _, consent = self.review(draft)
        saved = api(self.url, "libraryform", **consent)
        token = saved["reverse"]
        review = api(self.url, "libraryundo", token=token)
        definition.write_bytes(changed)
        before = snapshot(self.root)
        api(
            self.url,
            "libraryundo",
            token=token,
            digest=review["digest"],
            acknowledged=True,
            status=409,
        )
        self.assertEqual(snapshot(self.root), before)

    def test_refuse_unconfirmed_types_name_collisions_and_unlisted_destinations(self):
        draft = self.guarded()
        before = snapshot(self.root)
        for change in (
            {"types": {"weight": "float"}},
            {"types": TYPES | {"cost": "str"}},
            {"name": "internal_rate"},
            {"module": "other"},
            {"action": "calculate_shipping"},
            {"binding": "estimate"},
            {"destination": NEW | {"path": "../outside.py"}},
            {"destination": NEW | {"path": "parcel_ledger/rates/parcel.py"}},
            {"destination": NEW | {"path": "parcel_ledger.py"}},
            {"destination": draft["destination"] | {"parent": [99]}},
            {"destination": draft["destination"] | {"index": 99}},
        ):
            with self.subTest(change=change):
                api(
                    self.url,
                    "libraryform",
                    mode="review",
                    **(draft | change),
                    status=409,
                )
        api(
            self.url,
            "libraryform",
            mode="review",
            **draft,
            actor="identify",
            status=400,
        )
        self.assertEqual(snapshot(self.root), before)

    def test_stdlib_form_refuses_a_new_local_shadow_before_commit(self):
        draft = self.start("calendar.isleap", {"year": "int"})
        draft.update(
            action="leap", button="Check year", destination=NEW | {"title": "Dates"}
        )
        self.assertEqual(api(self.url, "library")["kind"], "stdlib")
        review, consent = self.review(draft)
        self.assertIn("+from calendar import isleap\n", review["diff"])
        self.assertIn("+leap = hug.library.bind(isleap, year=int)\n", review["diff"])
        self.assertIn("Year", review["html"])
        shadow = self.root / "CALENDAR.abi3.so"
        shadow.write_bytes(b"")
        before = snapshot(self.root)
        api(self.url, "libraryform", **consent, status=409)
        self.assertEqual(snapshot(self.root), before)
        shadow.unlink()
        before = snapshot(self.root)
        saved = api(self.url, "libraryform", **consent)
        self.assertIn(b"from calendar import isleap\n", self.app.read_bytes())
        self.reverse(saved)
        self.assertEqual(snapshot(self.root), before)

    def test_explicit_project_root_outside_the_application_cannot_author_an_import(
        self,
    ):
        before = snapshot(self.project)
        draft = self.start(application=self.project)
        self.assertEqual(api(self.url, "library")["kind"], "project")
        api(self.url, "libraryform", mode="review", **draft, status=409)
        self.assertEqual(snapshot(self.project), before)

    def test_nested_shadow_blocks_redo_without_overwriting_the_library(self):
        draft = self.start()
        _, consent = self.review(draft)
        saved = api(self.url, "libraryform", **consent)
        undo = self.reverse(saved)
        token = undo["reverse"]
        review = api(self.url, "libraryundo", token=token)
        (self.fixture.package / "rates/PARCEL.abi3.so").write_bytes(b"")
        before = snapshot(self.root)
        api(
            self.url,
            "libraryundo",
            token=token,
            digest=review["digest"],
            acknowledged=True,
            status=409,
        )
        self.assertEqual(snapshot(self.root), before)

    def test_direct_legacy_module_is_read_only(self):
        source = self.root / "legacy.py"
        source.write_bytes(b"""from pathlib import Path
from urllib.parse import urlencode, urlsplit
Path("imported").touch()
def normalize(raw):
    Path("called").touch()
    return raw.strip().lower()
""")
        before = snapshot(self.root)
        draft = self.start("legacy.normalize", {"raw": "str"})
        draft.update(
            action="clean", button="Normalize", destination=NEW | {"title": "Text"}
        )
        self.assertEqual(api(self.url, "librarypages")["pages"], [])
        review, consent = self.review(draft)
        self.assertIn("+clean = hug.library.bind(normalize, raw=str)\n", review["diff"])
        saved = api(self.url, "libraryform", **consent)
        self.assertEqual(
            snapshot(self.root), before | {"app.py": self.app.read_bytes()}
        )
        self.reverse(saved)
        self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
