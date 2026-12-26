"""Exercise library launch through the real CLI and restricted studio session."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "research/acceptance")]
from library_explorer_fixture import build, snapshot
from test_runtime import HUG, Project, api, server


class Library(Project):
    def start_library(self, directory, name):
        return self.enterContext(
            server(
                directory,
                HUG,
                "design",
                "--web",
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
        for op in ("project", "rescan", "runstatus"):
            api(url, op, status=409)
        self.assertEqual(snapshot(fixture.source), before)
        self.assertEqual(fixture.imports() + fixture.calls(), [])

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
