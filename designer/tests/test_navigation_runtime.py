"""A manual route edit can break a previously reviewed menu."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, api, server

APP = b"""import hug
hug.site(
    navigation=[
        ("Field notes", "/"),
        ("Previous issues", "/before"),
    ],
    accent="#245c90",
)


@hug.page("/")
def home():
    return hug.heading("Field notes")


@hug.page("/archive")
def archive():
    return hug.heading("Past issues")
"""
EXPECTED = APP.replace(b'"/before"', b'"/archive"')
FIX = {
    "navigation": [["Field notes", "/"], ["Previous issues", "/archive"]],
    "accent": "#245c90",
    "font": None,
    "spacing": None,
}


class NavigationRepair(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "file.py"
        self.app.write_bytes(APP)

    def start(self, launch="."):
        url = self.enterContext(
            server(self.root, HUG, "design", launch, "--no-open", python=sys.executable)
        )
        targets = api(url, "project")["targets"]
        index = next(i for i, t in enumerate(targets) if t["name"] == "home")
        doc = api(url, "open", target=index)
        return url, doc, {"target": index, "revision": doc["revision"]}

    def test_repair_only_missing_destinations_and_recheck_before_writing(self):
        url, doc, selection = self.start()
        self.assertEqual(doc["site_repair"], ["/before"])
        self.assertNotIn("<nav", doc["html"])
        self.assertIn("#245c90", doc["html"])
        for operation in (
            {"kind": "route", "route": "/before"},
            {"kind": "site", "site": dict(FIX, navigation=[["Other", "/new"]])},
            {"kind": "site", "site": dict(doc["site"], font="mono")},
        ):
            api(
                url,
                "manage",
                operation=operation,
                mode="review",
                status=409,
                **selection,
            )
        change = dict(selection, operation={"kind": "site", "site": FIX})
        review = api(url, "manage", mode="review", **change)
        self.assertIn("missing destinations", " ".join(review["review"]))
        self.assertIn("Previous issues", review["html"])
        self.assertNotIn("href=", review["html"])
        self.assertEqual(self.app.read_bytes(), APP)
        self.app.write_bytes(APP + b"# saved by another editor\n")
        api(
            url,
            "manage",
            mode="save",
            acknowledged=True,
            digest=review["digest"],
            status=409,
            **change,
        )
        self.assertTrue(self.app.read_bytes().endswith(b"# saved by another editor\n"))

    def test_limited_launch_cannot_activate_or_remove_other_pages(self):
        url, doc, selection = self.start("file.py:home")
        self.assertEqual([r["name"] for r in doc["site_routes"]], ["home"])
        api(
            url,
            "manage",
            operation={"kind": "site", "site": FIX},
            mode="review",
            status=409,
            **selection,
        )
        self.assertEqual(self.app.read_bytes(), APP)
        self.app.write_bytes(
            EXPECTED.replace(b'("Field notes", "/")', b'("Field notes", "/gone")')
        )
        doc = api(url, "open", target=selection["target"])
        self.assertEqual(doc["site_repair"], ["/gone"])
        api(
            url,
            "manage",
            operation={"kind": "site", "site": None},
            mode="review",
            target=selection["target"],
            revision=doc["revision"],
            status=409,
        )
        self.assertIn(b'("Previous issues", "/archive")', self.app.read_bytes())


if __name__ == "__main__":
    unittest.main()
