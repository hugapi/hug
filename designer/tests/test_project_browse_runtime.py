"""Exercise static large-folder browsing through the installed studio service."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, api, server

SENTINEL = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
TOOLS = (
    SENTINEL
    + b'''
__all__ = ["quote"]
def quote(weight: int, label: str = "PRIVATE_DEFAULT"):
    """Calculate postage.
    >>> quote(779314)
    779314
    """
    Path(__file__).with_name("called").touch()
    return weight
def unlisted():
    """PRIVATE_DOC"""
def _internal(): pass
'''
)
INIT = SENTINEL + b"from .rates import quote as shipping\n"
PROTECTED = (
    SENTINEL
    + b"""
import hug

def identify(request) -> str:
    Path(__file__).with_name("called").touch()
    raise PermissionError

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.heading("Members")
"""
)
TEMP = ".guibuilder-abcdef0123456789abcdef0123456789.tmp"


def tree(url, module="", **options):
    return api(url, "project_tree", module=module, **options)


def search(url, query, **options):
    return api(url, "project_search", query=query, **options)


class ProjectBrowse(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.write("parcel/__init__.py", INIT)
        self.write("parcel/rates.py", TOOLS)
        self.fillers = [
            self.write(
                f"more/m{i:03}.py", f"def cost{i:03}(n: int): return n\n".encode()
            )
            for i in range(255)
        ]

    def tearDown(self):
        for marker in ("imported", "called"):
            self.assertFalse(list(self.root.rglob(marker)))

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source)
        return path

    def launch(self, path="."):
        return server(
            self.root, HUG, "design", "--web", "--no-open", path, python=sys.executable
        )

    def test_exact_threshold_and_narrow_launch_never_widen(self):
        self.fillers[-1].unlink()
        with self.launch() as url:
            self.assertEqual(tree(url), {"deferred": False})
            tree(url, "parcel", status=409)
            search(url, "postage", status=409)
            self.assertGreaterEqual(len(api(url, "project")["targets"]), 255)
        self.fillers[-1].write_bytes(b"def incomplete(\n")
        with self.launch() as url:
            self.assertTrue(tree(url)["deferred"])
        for path in ("parcel/rates.py", "parcel/rates.py:quote"):
            with self.subTest(path=path), self.launch(path) as url:
                self.assertEqual(tree(url), {"deferred": False})
                tree(url, "parcel", status=409)
                search(url, "cost", status=409)
                targets = api(url, "project")["targets"]
                self.assertTrue(targets)
                self.assertFalse(any(t["name"].startswith("cost") for t in targets))

    def assert_no_adaptive_run(self, url):
        for surface in ("web", "native"):
            api(
                url,
                "adaptive_run_review",
                scope="parcel/rates.py",
                surface=surface,
                status=409,
            )

    def assert_desk(self, url, project):
        self.assertNotIn("adaptive", project)
        self.assertFalse(project["recovery"])
        self.assert_no_adaptive_run(url)
        api(url, "adaptive_scope", scope="parcel/rates.py", status=409)
        targets = {
            t["name"]: i for i, t in enumerate(project["targets"]) if not t["removed"]
        }
        self.assertEqual(api(url, "open", target=targets["quote"])["name"], "quote")
        desk = targets["desk"]
        page = api(url, "open", target=desk)
        self.assertEqual(page["actor"]["name"], "identify")
        self.assertEqual(page["actor"]["path"], "desk.py")
        review = api(
            url, "runreview", target=desk, revision=page["revision"], surface="native"
        )
        self.assertEqual(review["route"], "/desk")
        self.assertTrue(review["sign_in"])
        self.assertFalse(api(url, "runstatus")["running"])

    def test_protected_page_precedes_browsed_public_sibling(self):
        page = self.write("desk.py", PROTECTED)
        with self.launch() as url:
            self.assertTrue(tree(url)["deferred"])
            (hit,) = search(url, "parcel.rates.quote")["matches"]
            self.assertEqual(hit["name"], "quote")
            self.assertNotIn("target", hit)
            self.assert_no_adaptive_run(url)
            self.assert_desk(url, api(url, "project"))
        self.assertEqual(page.read_bytes(), PROTECTED)

    def test_new_page_between_browsing_and_activation_with_or_without_pending_save(
        self,
    ):
        for pending in (False, True):
            with self.subTest(pending=pending), self.launch() as url:
                (quote,) = tree(url, "parcel.rates")["callables"]
                self.assertEqual(quote["origin"], "parcel.rates.quote")
                self.assertNotIn("target", quote)
                page = self.write("desk.py", PROTECTED)
                if pending:
                    marker = self.write("more/" + TEMP, b"PRIVATE_STAGE")
                project = api(url, "project")
                if pending:
                    self.assertEqual(
                        [Path(p).as_posix() for p in project["recovery"]],
                        ["more/" + TEMP],
                    )
                    self.assertNotIn("adaptive", project)
                    self.assert_no_adaptive_run(url)
                    self.assertEqual(marker.read_bytes(), b"PRIVATE_STAGE")
                    marker.unlink()
                    project = api(url, "rescan")
                self.assert_desk(url, project)
                self.assertEqual(page.read_bytes(), PROTECTED)
                page.unlink()
        self.assertEqual((self.root / "parcel/rates.py").read_bytes(), TOOLS)

    def test_authored_page_after_full_scan_blocks_review_and_consumes_approval(self):
        scope = "parcel/rates.py"
        with self.launch() as url:
            self.assertIn("adaptive", api(url, "project"))
            for surface in ("web", "native"):
                with self.subTest(surface=surface):
                    review = api(
                        url, "adaptive_run_review", scope=scope, surface=surface
                    )
                    launch = {
                        "scope": scope,
                        "approval": review["approval"],
                        "trust": True,
                    }
                    page = self.write("more/desk.py", PROTECTED)
                    api(url, "adaptive_run", **launch, status=409)
                    page.unlink()
                    api(url, "adaptive_run", **launch, status=409)
                    self.write("more/desk.py", PROTECTED)
                    self.assert_no_adaptive_run(url)
                    page.unlink()
                    self.assertFalse(api(url, "runstatus")["running"])

    def test_refresh_retires_module_approval_when_authored_page_appears(self):
        with self.launch() as url:
            self.assertTrue(tree(url)["deferred"])
            self.assertIn("adaptive", api(url, "project"))
            review = api(
                url, "adaptive_run_review", scope="parcel/rates.py", surface="web"
            )
            self.assertEqual(review["functions"], ["quote"])
            self.write("desk.py", PROTECTED)
            current = api(url, "rescan")
            api(
                url,
                "adaptive_run",
                scope="parcel/rates.py",
                approval=review["approval"],
                trust=True,
                status=409,
            )
            self.assert_desk(url, current)

    def test_distant_failure_alias_and_explicit_transition_retry(self):
        distant = self.fillers[-1]
        original = distant.read_bytes()
        distant.write_bytes(b"def incomplete(\n")
        with self.launch() as url:
            initial = tree(url)
            self.assertEqual(initial["module"], "")
            self.assertTrue(initial["deferred"])
            self.assertFalse(initial["warnings"])
            self.assertEqual(
                [m["name"] for m in initial["modules"]], ["more", "parcel"]
            )
            api(url, "open", target=0, status=409)
            api(url, "rescan", status=409)
            api(
                url,
                "adaptive_run_review",
                scope="parcel/rates.py",
                surface="web",
                status=409,
            )
            api(
                url,
                "adaptive_layout",
                scope="project",
                layout="grid",
                order=[],
                status=409,
            )
            self.assertFalse((self.root / "hug.layout.toml").exists())
            package = tree(url, "parcel")
            self.assertEqual([m["name"] for m in package["modules"]], ["parcel.rates"])
            (alias,) = package["callables"]
            self.assertEqual(
                (alias["name"], alias["origin"], alias["evidence"]),
                ("shipping", "parcel.rates.quote", "reexport"),
            )
            rates = tree(url, "parcel.rates")
            (call,) = rates["callables"]
            self.assertEqual((call["name"], call["evidence"]), ("quote", "source"))
            self.assertEqual(call["doc"], "Calculate postage.")
            found = search(url, "POSTAGE")
            self.assertEqual(found["skipped"], 1)
            self.assertFalse(found["truncated"])
            self.assertEqual(
                found["matches"],
                [
                    {
                        "name": "quote",
                        "module": "parcel.rates",
                        "signature": call["signature"],
                        "doc": call["doc"],
                    }
                ],
            )
            for private in (
                "PRIVATE",
                "779314",
                "unlisted",
                "_internal",
                ">>>",
                str(self.root),
            ):
                self.assertNotIn(
                    private, json.dumps([package, rates, found], ensure_ascii=False)
                )
            self.assertFalse(search(url, "PRIVATE")["matches"])
            self.assertFalse(search(url, "shipping")["matches"])
            broken = tree(url, "more.m254")
            self.assertFalse(broken["callables"])
            self.assertTrue(broken["warnings"])
            error = json.loads(api(url, "project", status=409))["error"]
            self.assertIn(str(distant.relative_to(self.root)), error)
            self.assertIn("syntax", error)
            self.assertIn("hug design", error)
            self.assertNotIn(str(self.root), error)
            self.assertEqual(tree(url, "parcel.rates"), rates)
            distant.write_bytes(original)
            self.assertEqual(search(url, "cost254")["skipped"], 0)
            project = api(url, "project")
            self.assertIn("cost254", [t["name"] for t in project["targets"]])
            self.assertEqual(tree(url), {"deferred": False})
            tree(url, "parcel", status=409)
            search(url, "postage", status=409)
            self.assertEqual(project, api(url, "project"))

    def test_query_limits_ambiguity_and_non_project_paths(self):
        for path in (
            "build/generated.py",
            "dist/generated.py",
            "node_modules/app.py",
            "env/site.py",
            ".ignored/pkg.py",
            "_private/module.py",
            "same.py",
            "same/__init__.py",
            "same/child.py",
        ):
            self.write(path, SENTINEL + b"def not_listed(): pass\n")
        self.write("env/pyvenv.cfg", b"")
        self.write("stub.pyi", b"def not_listed(x: int) -> int: ...\n")
        self.write("extension.pyd" if os.name == "nt" else "extension.so", b"")
        self.write(
            "bridge.py",
            b"from build.generated import not_listed as hidden\n__all__ = ['hidden']\n",
        )
        with self.launch() as url:
            result = search(url, "not_listed")
            self.assertFalse(result["matches"])
            self.assertGreaterEqual(result["skipped"], 1)
            root = {m["name"]: m["kind"] for m in tree(url)["modules"]}
            self.assertEqual(root["same"], "ambiguous")
            self.assertEqual(root["stub"], "stub")
            self.assertEqual(root["extension"], "compiled")
            self.assertFalse(tree(url, "extension")["callables"])
            (stub,) = tree(url, "stub")["callables"]
            self.assertEqual(stub["evidence"], "stub")
            self.assertNotIn("target", stub)
            bridge = tree(url, "bridge")
            self.assertEqual(bridge["callables"], [])
            self.assertTrue(bridge["warnings"])
            for denied in ("build", "dist", "node_modules", "env", "_private"):
                self.assertNotIn(denied, root)
            for invalid in (
                "..",
                "parcel/rates.py",
                ".parcel",
                "parcel..rates",
                "other",
                "_private.module",
                "same",
                "same.child",
                "build.generated",
                "env.site",
            ):
                with self.subTest(module=invalid):
                    tree(url, invalid, status=409)
            for invalid in ("", " ", "x" * 129, "\t", "bad\u202e"):
                search(url, invalid, status=409)
            api(url, "project_search", query="cost", root=str(self.root), status=400)
            many = search(url, "cost")
            self.assertTrue(many["truncated"])
            self.assertEqual(len(many["matches"]), 100)
            self.assertEqual(many["matches"][-1]["name"], "cost099")
            exact = search(url, "more.m254.cost254")
            self.assertEqual([m["module"] for m in exact["matches"]], ["more.m254"])

    def test_alias_search_identifies_only_exported_bindings_once(self):
        self.write("rates.py", b"def quote(n: int): return n\nshipping = quote\n")
        self.write(
            "labels.py",
            b"def total(n: int): return n\nprice = total\n__all__ = ['price']\n",
        )
        with self.launch() as url:
            for module, expected in (
                ("rates", ["quote", "shipping"]),
                ("labels", ["price"]),
            ):
                calls = tree(url, module)["callables"]
                self.assertEqual([c["name"] for c in calls], expected)
                self.assertEqual(calls[-1]["evidence"], "alias")
                found = search(url, module + ".py")["matches"]
                self.assertEqual(
                    [m["name"] for m in found if m["module"] == module], expected
                )
            self.assertFalse(search(url, "total")["matches"])
            self.assertEqual(search(url, "labels.price")["matches"][0]["name"], "price")

    def test_pending_recovery_before_or_during_browse_requires_full_inventory(self):
        marker = self.root / "more" / TEMP
        contents = b"PRIVATE_STAGE\x00\xff"
        for pending_on_launch in (True, False):
            if pending_on_launch:
                marker.write_bytes(contents)
            with self.subTest(pending=pending_on_launch), self.launch() as url:
                if not pending_on_launch:
                    self.assertTrue(tree(url)["deferred"])
                    marker.write_bytes(contents)
                search(url, "quote", status=409)
                self.assertEqual(tree(url), {"deferred": False})
                project = api(url, "project")
                self.assertEqual(
                    [Path(name).as_posix() for name in project["recovery"]],
                    ["more/" + TEMP],
                )
                self.assertNotIn("PRIVATE_STAGE", str(project))
                self.assertEqual(marker.read_bytes(), contents)
            marker.unlink()

    @unittest.skipIf(os.name == "nt", "Creating links requires privileges on Windows.")
    def test_linked_sources_never_enter_the_tree_or_search(self):
        with tempfile.TemporaryDirectory() as external:
            other = Path(external) / "secret.py"
            other.write_bytes(b"def external_only(): pass\n")
            (self.root / "linked.py").symlink_to(other)
            (self.root / "elsewhere").symlink_to(
                Path(external), target_is_directory=True
            )
            with self.launch() as url:
                names = [m["name"] for m in tree(url)["modules"]]
                self.assertNotIn("linked", names)
                self.assertNotIn("elsewhere", names)
                self.assertFalse(search(url, "external_only")["matches"])
                for invalid in ("linked", "elsewhere.secret"):
                    tree(url, invalid, status=409)


if __name__ == "__main__":
    unittest.main()
