"""Exercise library launch through the real CLI and restricted studio session."""

import json
import os
import re
import socket
import sys
import unittest
from html import unescape
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "research/acceptance")]
from library_explorer_fixture import build, snapshot
from test_runtime import HUG, Project, api, request, server


class Library(Project):
    def start_library(self, directory, name, *flags):
        return self.enterContext(
            server(
                directory,
                HUG,
                "design",
                "--web",
                *flags,
                name,
                "--no-open",
                python=sys.executable,
            )
        )

    def test_project_package_scope_and_no_import(self):
        fixture = build(self.project)
        before = snapshot(fixture.source)
        url = self.start_library(fixture.source, "parcel_ledger.calculate_shipping")
        catalog = api(url, "library")
        self.assertEqual(catalog["selected"], "calculate_shipping")
        call = next(c for c in catalog["callables"] if c["name"] == catalog["selected"])
        self.assertEqual(call["origin"], "parcel_ledger.rates.parcel.quote")
        self.assertTrue(any(h["annotation"] == "float" for h in call["suggestions"]))
        self.assertNotIn(str(fixture.source), json.dumps(catalog))
        labels = api(url, "library", module="parcel_ledger.labels")
        self.assertEqual(labels["callables"][0]["fields"][0]["stub_type"], "str")
        for module in (
            "",
            "other",
            "parcel_ledger2",
            "parcel_ledger/../file",
            "parcel_ledger.__init__",
        ):
            api(url, "library", module=module, status=409)
        api(url, "library", root=str(self.project), status=400)
        for op in ("project", "rescan"):
            api(url, op, status=409)
        self.assertEqual(snapshot(fixture.source), before)
        self.assertEqual(fixture.imports() + fixture.calls(), [])

    def shipping(self):
        fixture = build(self.project)
        url = self.start_library(fixture.source, "parcel_ledger.calculate_shipping")
        catalog = api(url, "library")
        return (
            fixture,
            url,
            {
                "module": catalog["module"],
                "name": catalog["selected"],
                "revision": catalog["revision"],
                "surface": "web",
                "types": {"weight": "float"},
            },
        )

    def test_review_does_not_grant_consent_or_survive_replacement(self):
        f, url, choice = self.shipping()
        before = snapshot(f.source)
        for invalid in (
            {"revision": "stale"},
            {"types": {}},
            {"surface": "dev"},
            {"module": "outside"},
            {"name": "not_exported"},
            {"types": {"weight": "unknown"}},
            {"types": {"unrelated": "str"}},
        ):
            api(url, "libraryreview", **(choice | invalid), status=409)
        review = api(url, "libraryreview", **choice)
        self.assertEqual(review["target"], "parcel_ledger.calculate_shipping")
        self.assertEqual(review["origin"], "parcel_ledger.rates.parcel.quote")
        self.assertEqual(review["types"], choice["types"])
        self.assertEqual(review["kind"], "web")
        self.assertEqual(review["source"], "project")
        self.assertIn("import", review["review"].lower())
        self.assertIn("submitting", review["review"].lower())
        self.assertNotIn(json.dumps(str(f.source))[1:-1], json.dumps(review))
        api(url, "libraryrun", approval=review["review"], trust=True, status=409)
        review = api(url, "libraryreview", **choice)
        api(url, "libraryrun", approval=review["approval"], trust=False, status=409)
        api(url, "libraryrun", approval=review["approval"], trust=True, status=409)
        first = api(url, "libraryreview", **choice)
        second = api(url, "libraryreview", **choice)
        self.assertNotEqual(first["approval"], second["approval"])
        api(url, "libraryrun", approval=first["approval"], trust=True, status=409)
        self.assertEqual(snapshot(f.source), before)
        self.assertEqual(api(url, "runstatus"), {"running": False})
        self.assertEqual(f.imports() + f.calls(), [])

    def test_declared_constraints_prevent_review_before_import(self):
        path = self.project / "tools.py"
        path.write_bytes(b"""from pathlib import Path
Path(__file__).with_name("imported").touch()
import hug

@hug.ui("/private")
def bound(value: str): pass

def guarded(*, _actor): pass
def positional(*weights): pass
def named(**options): pass
def sensitive(password: str): pass
def inferred(token=False): pass
def inconsistent(enabled: bool = 1): pass
def incompatible(enabled: bool = None): pass
def missing(enabled=None): pass
""")
        url = self.start_library(self.project, "tools", "--library")
        catalog = api(url, "library")
        for name, types in (
            ("bound", {}),
            ("guarded", {}),
            ("positional", {"weights": "int"}),
            ("named", {"options": "str"}),
            ("sensitive", {}),
            ("inferred", {}),
            ("inconsistent", {}),
            ("incompatible", {"enabled": "bool"}),
            ("missing", {"enabled": "bool"}),
        ):
            with self.subTest(name=name):
                self.assertIn(name, [call["name"] for call in catalog["callables"]])
                api(
                    url,
                    "libraryreview",
                    module="tools",
                    name=name,
                    revision=catalog["revision"],
                    surface="web",
                    types=types,
                    status=409,
                )
        self.assertFalse((self.project / "imported").exists())

    def test_declared_input_and_default_survive_a_trusted_form(self):
        source = self.project / "scales.py"
        source.write_text("def declared(weight: float = 2.5): return weight\n")
        url = self.start_library(self.project, "scales.declared", "--library")
        catalog = api(url, "library")
        (weight,) = catalog["callables"][0]["fields"]
        self.assertEqual((weight["type"], weight["default"]), ("float", "2.5"))
        choice = {
            "module": "scales",
            "name": "declared",
            "revision": catalog["revision"],
            "surface": "web",
        }
        api(url, "libraryreview", **choice, types={"weight": "str"}, status=409)
        run, app, _ = self.open_form(url, choice | {"types": {}})
        self.assertIn('value="2.5"', request(app)[0])
        self.assertEqual(self.submit(app, {}), "2.5")
        api(url, "stop", id=run)

    def test_changed_defining_module_expires_alias_approval(self):
        f, url, choice = self.shipping()
        decision = api(url, "libraryreview", **choice)
        definition = f.package / "rates/parcel.py"
        definition.write_bytes(definition.read_bytes() + b"\n# edited outside studio\n")
        before = snapshot(f.source)
        api(url, "libraryrun", approval=decision["approval"], trust=True, status=409)
        api(url, "libraryreview", **choice, status=409)
        self.assertNotEqual(api(url, "library")["revision"], choice["revision"])
        self.assertEqual(snapshot(f.source), before)
        self.assertEqual(f.imports() + f.calls(), [])

    def open_form(self, url, choice):
        approved = api(url, "libraryreview", **choice)["approval"]
        # The approval includes the exact target, surface and control choices.
        api(url, "libraryrun", approval=approved, trust=True, types={}, status=400)
        run = api(url, "libraryrun", approval=approved, trust=True)
        self.assertTrue(run["running"])
        self.assertEqual(run["kind"], "web")
        self.assertNotIn("approval", run)
        self.assertEqual(api(url, "runstatus"), run)
        app = urlsplit(run["url"])
        self.assertEqual(
            (app.scheme, app.hostname, app.path), ("http", "127.0.0.1", "/")
        )
        self.assertNotEqual(app.port, url.port)
        return run["id"], app, approved

    def submit(self, app, values, *, status=200):
        html, cookie = request(app)
        for field in values:
            self.assertIn(f'name="{field}"', html)
        headers = {
            "Cookie": cookie.split(";", 1)[0],
            "Content-Type": "application/x-www-form-urlencoded",
        }
        request(app, "/", urlencode(values), headers, status=403)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        data = urlencode(values | {"_hug_csrf": token})
        body, _ = request(app, "/", data, headers, status=status)
        if status != 200:
            return body
        result = re.search(r'id="hug-result">(.*?)</pre>', body, re.DOTALL)
        self.assertIsNotNone(result)
        return unescape(result[1])

    def test_trusted_reexport_requires_separate_submission_and_scoped_stop(self):
        f, url, choice = self.shipping()
        before = snapshot(f.source)
        run, app, approval = self.open_form(url, choice)
        self.assertEqual(
            f.imports(),
            ["parcel_ledger", "parcel_ledger.rates", "parcel_ledger.rates.parcel"],
        )
        request(app, "/internal_rate", status=404)
        self.assertEqual(f.calls(), [])
        self.assertEqual(
            self.submit(app, {"weight": "10", "international": "true"}), "45.0"
        )
        self.assertEqual(f.calls(), ["parcel_ledger.rates.parcel.quote"])
        api(url, "stop", id="another-window", status=409)
        self.assertEqual(api(url, "runstatus")["id"], run)
        self.assertEqual(api(url, "stop", id=run), {"running": False})
        with (
            self.assertRaises(OSError),
            socket.create_connection((app.hostname, app.port), timeout=1),
        ):
            self.fail("The reviewed library application still accepts connections.")
        api(url, "libraryrun", approval=approval, trust=True, status=409)
        self.assertEqual(snapshot(f.source), before)

    def test_explicit_library_launch_for_local_unannotated_function(self):
        legacy = self.project / "legacy.py"
        contents = b"""from pathlib import Path
Path(__file__).with_name("imported").touch()

def normalize(raw):
    Path(__file__).with_name("called").touch()
    return raw.strip().lower()
"""
        legacy.write_bytes(contents)
        url = self.start_library(self.project, "legacy.normalize", "--library")
        data = api(url, "library")
        self.assertEqual(data["kind"], "project")
        self.assertEqual(data["selected"], "normalize")
        self.assertFalse((self.project / "imported").exists())
        run, app, _ = self.open_form(
            url,
            {
                "module": "legacy",
                "name": "normalize",
                "revision": data["revision"],
                "surface": "web",
                "types": {"raw": "str"},
            },
        )
        self.assertTrue((self.project / "imported").exists())
        self.assertFalse((self.project / "called").exists())
        self.assertEqual(self.submit(app, {"raw": "  Ledger  "}), "ledger")
        self.assertTrue((self.project / "called").exists())
        api(url, "stop", id=run)
        self.assertEqual(legacy.read_bytes(), contents)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display preflight")
    def test_native_approval_without_local_display_fails_before_import(self):
        with patch.dict(
            os.environ,
            DISPLAY="",
            WAYLAND_DISPLAY="",
            XDG_RUNTIME_DIR="",
            QT_QPA_PLATFORM="",
        ):
            f, url, choice = self.shipping()
        review = api(url, "libraryreview", **(choice | {"surface": "native"}))
        self.assertEqual(review["kind"], "native")
        error = api(
            url, "libraryrun", approval=review["approval"], trust=True, status=409
        )
        self.assertIn("display", error.lower())
        self.assertEqual(api(url, "runstatus"), {"running": False})
        self.assertEqual(f.imports() + f.calls(), [])

    def test_qualified_unverified_extension_uses_only_reviewed_inputs(self):
        spec = find_spec("math")
        if not spec or not (spec.origin or "").endswith(tuple(EXTENSION_SUFFIXES)):
            self.skipTest("Requires a file-backed math extension.")
        if Path(spec.origin).with_name("math.pyi").is_file():
            self.skipTest("This math extension has a signature stub.")
        url = self.start_library(self.project, "math.sqrt")
        view = api(url, "library")
        self.assertEqual(view["selected"], "sqrt")
        self.assertEqual(view["module_kind"], "compiled")
        (member,) = view["callables"]
        self.assertEqual(member["evidence"], "unverified")
        self.assertIsNone(member["signature"])
        self.assertEqual(member["fields"], [])
        choice = {
            "module": "math",
            "name": "sqrt",
            "revision": view["revision"],
            "surface": "web",
            "types": {"x": "float"},
        }
        api(url, "libraryreview", **(choice | {"name": "sin"}), status=409)
        api(
            url,
            "libraryreview",
            **(choice | {"types": {"_private": "int"}}),
            status=409,
        )
        native = api(url, "libraryreview", **(choice | {"surface": "native"}))
        self.assertEqual(native["types"], choice["types"])
        self.assertEqual(native["kind"], "native")
        run, app, _ = self.open_form(url, choice)
        self.assertEqual(self.submit(app, {"x": "81"}), "9.0")
        failure = self.submit(app, {"x": "-1"}, status=500)
        self.assertIn("No result was available", failure)
        for detail in ("Traceback", "ValueError", "math domain error"):
            self.assertNotIn(detail, failure)
        api(url, "stop", id=run)

    def test_source_suggestion_requires_a_deliberate_type(self):
        url = self.start_library(self.project, "calendar.isleap")
        view = api(url, "library")
        choice = {
            "module": "calendar",
            "name": "isleap",
            "revision": view["revision"],
            "surface": "web",
            "types": {"year": "int"},
        }
        api(url, "libraryreview", **(choice | {"types": {}}), status=409)
        run, app, _ = self.open_form(url, choice)
        self.assertEqual(self.submit(app, {"year": "2024"}), "true")
        self.assertEqual(self.submit(app, {"year": "2023"}), "false")
        api(url, "stop", id=run)

    def test_module_and_function_from_standard_library(self):
        for name, leaf in [("calendar.isleap", "isleap"), ("colorsys", "rgb_to_hsv")]:
            with self.subTest(name=name):
                url = self.start_library(self.project, name)
                data = api(url, "library")
                self.assertEqual(data["kind"], "stdlib")
                self.assertIn(leaf, [c["name"] for c in data["callables"]])
                self.assertEqual(data["selected"], leaf if "." in name else None)


if __name__ == "__main__":
    unittest.main()
