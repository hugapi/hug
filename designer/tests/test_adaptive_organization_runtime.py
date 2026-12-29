"""Check module organization with installed studio and Hug in disposable projects."""

import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, api, environment, request, server

MODULE = "parcel/tools.py"
SUM = f"{MODULE}:sum"
QUOTE = f"{MODULE}:quote"
DAYS = f"{MODULE}:days"
EMPTY = {"hidden": [], "groups": {}}
ORGANIZATION = {"hidden": [SUM], "groups": {QUOTE: 'Postal "rates" #1'}}
CHANGE = {
    "scope": MODULE,
    "layout": "inherit",
    "order": [],
    "organization": ORGANIZATION,
}
TOOLS = b"""from pathlib import Path

Path(__file__).with_name("imported").touch()

def quote(weight: float) -> float:
    return weight * 3

def sum(left: int, right: int) -> int:
    Path(__file__).with_name("called").touch()
    return left + right

def days(distance: int) -> int:
    return distance // 100
"""
OTHER = b"""from pathlib import Path

Path(__file__).with_name("imported").touch()

def sum(left: int, right: int) -> int:
    return left - right
"""
PROTECTED = b"""
def session(_owner: str = "PRIVATE_DEFAULT"):
    "PRIVATE_DOC"
    return _owner

def _internal():
    return False
"""


def scope(url, path=MODULE):
    return api(url, "adaptive_scope", scope=path)["adaptive"]


class Organization(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.layout = self.root / "hug.layout.toml"
        self.tools = self.root / MODULE
        self.tools.parent.mkdir()
        self.tools.write_bytes(TOOLS)
        self.other = self.root / "other.py"
        self.other.write_bytes(OTHER)

    def launch(self, path="."):
        return server(
            self.root, HUG, "design", "--web", "--no-open", path, python=sys.executable
        )

    def assert_inert(self):
        for marker in ("imported", "called"):
            self.assertFalse(list(self.root.rglob(marker)))

    def save(self, url, change, review):
        saved = api(url, "adaptive_layout", digest=review["digest"], **change)
        self.assertTrue(saved["saved"])
        api(url, "rescan")
        return scope(url)

    def test_organization_only_preserves_layout_order_comments_and_exact_inverse(self):
        before = (
            b"# shared settings\r\n[project]\r\nlayout = 'grid'\r\n"
            b"[modules.'parcel/tools.py'] # owner\r\nlayout = 'stack' # keep\r\n"
            b"order = ['parcel/tools.py:days']\r\n"
            b"hidden = [] # temporary\r\ngroups = {} # names\r\n"
            b"[other]\r\nlabel = 'untouched'\r\n"
        )
        self.layout.write_bytes(before)
        companion = self.tools.with_suffix(".hug.toml")
        companion.write_bytes(b"# field settings\r\n")
        with self.launch() as url:
            original = scope(url)
            change = CHANGE | {"layout": "stack", "order": original["order"]}
            review = api(url, "adaptive_layout", **change)
            self.assertEqual(self.layout.read_bytes(), before)
            self.assertEqual(review["adaptive"]["entries"], original["entries"])
            self.assertEqual(
                review["adaptive"]["origins"]["organization"], ORGANIZATION
            )
            self.assertIn("--- hug.layout.toml\n+++ hug.layout.toml", review["diff"])
            changes = [
                line
                for line in review["diff"].splitlines()[2:]
                if line.startswith(("+", "-"))
            ]
            self.assertEqual(
                changes,
                [
                    "-hidden = [] # temporary",
                    "-groups = {} # names",
                    '+hidden = ["parcel/tools.py:sum"] # temporary',
                    r'+groups = { "parcel/tools.py:quote" = "Postal \"rates\" #1" } # names',
                ],
            )
            view = self.save(url, change, review)
            self.assertEqual(view["origins"], review["adaptive"]["origins"])
            self.assertEqual(view["order"], original["order"])
            self.assertEqual(view["preference"], "stack")
            after = self.layout.read_bytes()
            self.assertEqual(
                after,
                before.replace(
                    b"hidden = [] # temporary\r\ngroups = {} # names",
                    "\r\n".join(line[1:] for line in changes[2:]).encode(),
                ),
            )
            api(url, "adaptive_layout", status=409, **change)
            for operation, expected in (("undo", before), ("redo", after)):
                self.assertEqual(scope(url)["history"], operation)
                inverse = api(url, "adaptive_undo")
                self.assertIn("groups", inverse["diff"])
                api(url, "adaptive_undo", digest=inverse["digest"])
                api(url, "adaptive_undo", digest=inverse["digest"], status=409)
                self.assertEqual(self.layout.read_bytes(), expected)
                api(url, "rescan")
        self.assertEqual(companion.read_bytes(), b"# field settings\r\n")
        self.assertEqual(self.tools.read_bytes(), TOOLS)
        self.assertEqual(self.other.read_bytes(), OTHER)
        self.assert_inert()

    def test_combined_review_binds_order_scope_layout_and_exact_organization(self):
        with self.launch() as url:
            ids = {e["name"]: e["target"] for e in scope(url)["entries"]}
            order = [ids["days"], ids["sum"]]
            change = CHANGE | {"layout": "sidebar", "order": order}
            for mismatch in (
                {"layout": "grid"},
                {"order": order[::-1]},
                {"scope": "other.py"},
                {"organization": ORGANIZATION | {"hidden": [DAYS]}},
                {"organization": ORGANIZATION | {"groups": {QUOTE: "Other"}}},
                {"organization": EMPTY},
            ):
                with self.subTest(mismatch=mismatch):
                    token = api(url, "adaptive_layout", **change)["digest"]
                    api(
                        url,
                        "adaptive_layout",
                        digest=token,
                        status=409,
                        **(change | mismatch),
                    )
                    api(url, "adaptive_layout", digest=token, status=409, **change)
                    self.assertFalse(self.layout.exists())
            omitted = {k: v for k, v in change.items() if k != "organization"}
            old = api(url, "adaptive_layout", **change)
            api(url, "adaptive_layout", digest=old["digest"], status=409, **omitted)
            stale = api(url, "adaptive_layout", **omitted)
            current = api(url, "adaptive_layout", **change)
            api(
                url,
                "adaptive_layout",
                digest=current["digest"],
                diff="forged",
                status=400,
                **change,
            )
            api(url, "adaptive_layout", digest=stale["digest"], status=409, **omitted)
            self.assertFalse(self.layout.exists())
            view = self.save(url, change, current)
            self.assertEqual(view["layout"], "sidebar")
            self.assertEqual(view["order"], order)
            self.assertEqual(
                [e["name"] for e in view["entries"]], ["days", "sum", "quote"]
            )
            saved = tomllib.loads(self.layout.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["modules"][MODULE],
                ORGANIZATION | {"layout": "sidebar", "order": [DAYS, SUM]},
            )
            # Legacy layout changes omit organization and must preserve it.
            legacy = omitted | {"layout": "stack", "order": []}
            view = self.save(url, legacy, api(url, "adaptive_layout", **legacy))
            self.assertEqual(view["origins"]["organization"], ORGANIZATION)
        self.assert_inert()

    def test_rejects_unauthorized_targets_last_visible_and_unreviewable_settings(self):
        self.tools.write_bytes(TOOLS + PROTECTED)
        with self.launch() as url:
            for path, layout in (("project", "auto"), ("parcel", "inherit")):
                api(
                    url,
                    "adaptive_layout",
                    status=409,
                    **(CHANGE | {"scope": path, "layout": layout}),
                )
            for key in (
                "sum",
                "other.py:sum",
                f"{MODULE}:missing",
                f"{MODULE}:_internal",
                f"{MODULE}:session",
            ):
                for org in ({"hidden": [key]}, {"groups": {key: "Rates"}}):
                    result = api(
                        url,
                        "adaptive_layout",
                        status=409,
                        **(CHANGE | {"organization": EMPTY | org}),
                    )
                    self.assertNotIn("PRIVATE", result)
            for org in (
                {"hidden": [SUM, SUM]},
                {"hidden": [SUM, QUOTE, DAYS]},
                {"groups": {DAYS: " "}},
                {"groups": {DAYS: "a\nb"}},
            ):
                api(
                    url,
                    "adaptive_layout",
                    status=409,
                    **(CHANGE | {"organization": EMPTY | org}),
                )
            self.assertFalse(self.layout.exists())
            commented = b"[modules.'parcel/tools.py']\nhidden=[\n 'parcel/tools.py:days', # keep\n]\n"
            self.layout.write_bytes(commented)
            api(url, "adaptive_layout", status=409, **CHANGE)
            self.assertEqual(self.layout.read_bytes(), commented)
        self.assert_inert()

    def test_conflicts_preserve_other_edits_and_require_a_fresh_review(self):
        with self.launch() as url:
            for path, content in (
                (self.other, OTHER + b"# unrelated edit\n"),
                (self.tools, TOOLS.replace(b"* 3", b"* 4")),
                (self.layout, b"# someone else's edit\r\n"),
                (
                    self.root / "private.py",
                    b'import hug\n@hug.page("/")\ndef _home(): return hug.heading("Home")\n',
                ),
            ):
                with self.subTest(file=path.name):
                    original = path.read_bytes() if path.exists() else None
                    token = api(url, "adaptive_layout", **CHANGE)["digest"]
                    path.write_bytes(content)
                    api(url, "adaptive_layout", digest=token, status=409, **CHANGE)
                    self.assertEqual(path.read_bytes(), content)
                    if path.name == "private.py":
                        api(url, "adaptive_layout", status=409, **CHANGE)
                    if original is None:
                        path.unlink()
                    else:
                        path.write_bytes(original)
                    api(url, "adaptive_layout", digest=token, status=409, **CHANGE)
                    self.assertFalse(self.layout.exists())
            self.save(url, CHANGE, api(url, "adaptive_layout", **CHANGE))
            saved = self.layout.read_bytes()
            token = api(url, "adaptive_undo")["digest"]
            self.layout.write_bytes(saved + b"# external\n")
            api(url, "adaptive_undo", digest=token, status=409)
            self.assertEqual(self.layout.read_bytes(), saved + b"# external\n")
            self.layout.write_bytes(saved)
            api(url, "adaptive_undo", digest=token, status=409)
            fresh = api(url, "adaptive_undo")
            api(url, "adaptive_undo", digest=fresh["digest"])
            self.assertFalse(self.layout.exists())
        self.assert_inert()

    def test_rename_can_reset_stale_order_hidden_and_group_together(self):
        before = (
            b"[modules.'parcel/tools.py']\norder = ['parcel/tools.py:sum'] # first\nhidden = ['parcel/tools.py:sum'] # old\n"
            b"groups = { 'parcel/tools.py:sum' = 'Old' } # keep\n"
        )
        self.layout.write_bytes(before)
        with self.launch() as url:
            self.tools.write_bytes(TOOLS.replace(b"def sum(", b"def add("))
            api(url, "rescan")
            self.assertIn("hug.layout.toml", scope(url)["warning"])
            api(url, "adaptive_run_review", scope=MODULE, surface="web", status=409)
            reset = CHANGE | {"organization": EMPTY}
            review = api(url, "adaptive_layout", **reset)
            self.assertEqual(self.layout.read_bytes(), before)
            self.assertIsNone(self.save(url, reset, review)["warning"])
            self.assertEqual(
                self.layout.read_bytes(),
                b"[modules.'parcel/tools.py']\norder = [] # first\nhidden = [] # old\ngroups = {} # keep\n",
            )
        self.assert_inert()

    def test_reset_reviews_live_hides_and_refuses_stale_curation(self):
        before = (
            b"[modules.'parcel/tools.py']\norder = ['parcel/tools.py:gone']\n"
            b"hidden = ['parcel/tools.py:gone', 'parcel/tools.py:quote']\n"
        )
        reset = CHANGE | {"organization": EMPTY}
        self.layout.write_bytes(before)
        with self.launch() as url:
            review = api(url, "adaptive_layout", **reset)
            change = review["membership"]
            self.assertEqual(change["before"]["included"], [DAYS, SUM])
            self.assertEqual(change["after"]["included"], [DAYS, QUOTE, SUM])
            self.assertNotIn("gone", str(change))
            self.assertEqual(self.layout.read_bytes(), before)
            stale = before + (
                b"[visual.'parcel/tools.py']\nversion = 1\n"
                b"members = ['parcel/tools.py:gone']\n"
            )
            self.layout.write_bytes(stale)
            api(url, "adaptive_layout", digest=review["digest"], status=409, **reset)
            api(url, "rescan")
            api(url, "adaptive_layout", status=409, **reset)
            self.assertEqual(self.layout.read_bytes(), stale)
        self.assert_inert()

    def test_new_tool_is_visible_and_does_not_join_an_authored_group(self):
        self.layout.write_bytes(b"[packages.parcel]\norder = ['parcel/tools.py:sum']\n")
        with self.launch() as url:
            ids = {e["name"]: e["target"] for e in scope(url)["entries"]}
            change = CHANGE | {"order": [ids["days"]]}
            view = self.save(url, change, api(url, "adaptive_layout", **change))
            self.assertEqual(view["order"], [ids["days"]])
            self.assertEqual(scope(url, "parcel")["order"], [ids["sum"]])
            before = self.layout.read_bytes()
            review = api(url, "adaptive_run_review", scope=MODULE, surface="web")
            self.assertEqual(review["functions"], ["days", "quote"])
            self.tools.write_bytes(
                TOOLS + b"\ndef tax(price: int) -> int: return price // 10\n"
            )
            api(
                url,
                "adaptive_run",
                scope=MODULE,
                approval=review["approval"],
                trust=True,
                status=409,
            )
            api(url, "rescan")
            api(url, "adaptive_undo", status=409)
            view = scope(url)
            self.assertEqual(view["origins"]["organization"], ORGANIZATION)
            self.assertEqual(
                [e["name"] for e in view["entries"]], ["days", "sum", "quote", "tax"]
            )
            self.assertEqual(
                view["sections"],
                [
                    {"label": "Other tools", "names": ["days", "tax"]},
                    {"label": ORGANIZATION["groups"][QUOTE], "names": ["quote"]},
                ],
            )
            self.assertEqual(scope(url, "parcel")["sections"], view["sections"])
            approval = api(url, "adaptive_run_review", scope=MODULE, surface="web")
            self.assertEqual(approval["functions"], ["days", "tax", "quote"])
            self.assertEqual(self.layout.read_bytes(), before)
        self.assert_inert()

    def test_hidden_function_remains_explicit_and_absent_from_approved_web_module(self):
        with self.launch() as url:
            model = self.save(url, CHANGE, api(url, "adaptive_layout", **CHANGE))
            self.assertEqual(model["origins"]["organization"], ORGANIZATION)
            target = next(e["target"] for e in model["entries"] if e["name"] == "sum")
            self.assertEqual(api(url, "open", target=target)["name"], "sum")
            self.assertEqual(scope(url, "other.py")["origins"]["organization"], EMPTY)
            for surface in ("native", "web"):
                review = api(url, "adaptive_run_review", scope=MODULE, surface=surface)
                self.assertEqual(review["functions"], ["quote", "days"])
            self.assert_inert()
            started = api(
                url,
                "adaptive_run",
                scope=MODULE,
                approval=review["approval"],
                trust=True,
            )
            try:
                html, _ = request(urlsplit(started["url"]))
                self.assertIn('name="weight"', html)
                self.assertIn('name="distance"', html)
                self.assertNotIn('name="left"', html)
                self.assertNotIn('name="right"', html)
            finally:
                api(url, "stop", id=started["id"])
        marker = self.tools.with_name("imported")
        self.assertTrue(marker.exists())
        marker.unlink()
        with self.launch(SUM) as url:
            self.assertEqual(
                [t["name"] for t in api(url, "project")["targets"]], ["sum"]
            )
            api(url, "adaptive_layout", status=409, **CHANGE)
            api(url, "adaptive_run_review", scope=MODULE, surface="web", status=409)
            self.assertEqual(api(url, "open", target=0)["name"], "sum")
        self.assert_inert()
        explicit = subprocess.run(
            [HUG, "run", SUM, "12", "8"],
            cwd=self.root,
            env=environment(sys.executable),
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        self.assertEqual(explicit.stdout.strip(), "20")
        self.assertTrue(self.tools.with_name("called").exists())
        self.assertFalse(self.other.with_name("imported").exists())


if __name__ == "__main__":
    unittest.main()
