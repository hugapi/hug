"""Exercise static adaptive discovery through the installed editor."""

import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import EXAMPLES, HUG, api, request, server

SHIPPING = (
    (EXAMPLES / "shipping" / "file.py").read_bytes()
    + b'''

def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2
'''
)
SENTINEL = b'from pathlib import Path\nPath("imported").touch()\n'


class Adaptive(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "file.py"
        self.file.write_bytes(SENTINEL + SHIPPING)

    def launch(self, scope):
        return server(
            self.root, HUG, "design", "--web", "--no-open", scope, python=sys.executable
        )

    def test_directory_and_file_use_the_same_inert_forms(self):
        for scope in (".", "file.py"):
            with self.subTest(scope=scope), self.launch(scope) as url:
                view = api(url, "project")["adaptive"]
                self.assertEqual(view["layout"], "grid")
                entries = view["entries"]
                self.assertEqual(
                    [e["name"] for e in entries], ["calculate_shipping", "sum"]
                )
                self.assertIn("Calculate the cost", entries[0]["doc"])
                self.assertIn("weight: float", entries[0]["signature"])
                for e in entries:
                    self.assertTrue(e["eligible"])
                    doc = api(url, "open", target=e["target"])
                    self.assertEqual(doc["name"], e["name"])
                    self.assertNotIn("<form", doc["html"])
                    self.assertNotIn("<script", doc["html"])
                self.assertEqual(self.file.read_bytes(), SENTINEL + SHIPPING)
                self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_scope_cache_invalidated_by_another_clients_rescan(self):
        with self.launch(".") as url:
            first = api(url, "project")["adaptive"]["scope_revision"]
            self.assertEqual(api(url, "rescan")["adaptive"]["scope_revision"], first)
            (self.root / "new.py").write_bytes(SENTINEL + SHIPPING)
            second = api(url, "rescan")["adaptive"]["scope_revision"]
            self.assertNotEqual(second, first)
            api(
                url, "adaptive_scope", scope="file.py", scope_revision=first, status=409
            )
            current = api(url, "adaptive_scope", scope="file.py", scope_revision=second)
            self.assertEqual(current["adaptive"]["scope_revision"], second)
            self.assertNotIn("scopes", current["adaptive"])
            self.assertFalse((self.root / "imported").exists())

    def test_named_launch_never_expands_or_lists_siblings(self):
        with self.launch("file.py:calculate_shipping") as url:
            for op in ("project", "rescan"):
                view = api(url, op)
                self.assertNotIn("adaptive", view)
                self.assertEqual(
                    [t["name"] for t in view["targets"]], ["calculate_shipping"]
                )
                api(url, "open", target=1, status=409)

    def test_duplicate_names_and_new_modules_keep_their_identity(self):
        source = SENTINEL + b"def sum(x: int, y: int): return x+y\n"
        for name in ("parcel", "inventory", "desk"):
            folder = self.root / name / "tools"
            folder.mkdir(parents=True)
            (folder / "prices.py").write_bytes(source)
        with self.launch(".") as url:
            first = api(url, "project")["adaptive"]
            self.assertEqual(first["layout"], "sidebar")
            prior = {
                e["file"]: e["target"] for e in first["entries"] if e["name"] == "sum"
            }
            self.assertEqual(len(prior), 4)
            (self.root / "aaa.py").write_bytes(source)
            current = api(url, "rescan")["adaptive"]
            for e in current["entries"]:
                if e["name"] == "sum" and e["file"] in prior:
                    self.assertEqual(e["target"], prior[e["file"]])
                    self.assertFalse(Path(e["file"]).is_absolute())
            self.assertEqual(len(current["entries"]), 6)
        self.assertFalse((self.root / "imported").exists())

    def test_review_layout_save_refresh_undo_and_reopen(self):
        settings = self.root / "hug.layout.toml"
        change = {"layout": "stack", "order": [1, 0]}
        with self.launch(".") as url:
            view = api(url, "project")["adaptive"]
            self.assertTrue(view["editable"])
            review = api(url, "adaptive_layout", **change)
            self.assertFalse(settings.exists())
            self.assertIn("hug.layout.toml", review["diff"])
            self.assertEqual(review["adaptive"]["entries"][0]["name"], "sum")
            self.assertEqual(review["adaptive"]["layout"], "stack")
            api(url, "adaptive_layout", digest=review["digest"], **change)
            saved = settings.read_bytes()
            self.assertEqual(api(url, "rescan")["adaptive"]["history"], "undo")
            for label in ("undo", "redo"):
                undo = api(url, "adaptive_undo")
                self.assertIn("hug.layout.toml", undo["diff"])
                api(url, "adaptive_undo", digest=undo["digest"])
                self.assertEqual(settings.exists(), label == "redo")
            self.assertEqual(settings.read_bytes(), saved)
        for scope in ("file.py", "."):
            with self.launch(scope) as url:
                view = api(url, "project")["adaptive"]
                self.assertEqual(view["layout"], "stack")
                self.assertEqual([item["target"] for item in view["entries"]], [1, 0])
                self.assertEqual(
                    view["origins"],
                    {
                        "layout": "project",
                        "layout_reason": "Set by hug.layout.toml to stack.",
                        "order": ["project"],
                        "organization": {"groups": {}, "hidden": []},
                    },
                )
                self.assertEqual(view["order"], [1, 0] if scope == "." else [])
                self.assertEqual(
                    view["preference"], "stack" if scope == "." else "inherit"
                )
                self.assertEqual(view["editable"], scope == ".")
                if scope != ".":
                    api(url, "adaptive_layout", layout="auto", order=[], status=409)
                    continue
                reset = api(url, "adaptive_layout", layout="auto", order=[])
                api(
                    url,
                    "adaptive_layout",
                    layout="auto",
                    order=[],
                    digest=reset["digest"],
                )
                self.assertEqual(api(url, "rescan")["adaptive"]["layout"], "grid")
        self.assertEqual(self.file.read_bytes(), SENTINEL + SHIPPING)
        self.assertFalse((self.root / "imported").exists())

    def test_stale_sources_and_layout_refuse_the_original_approval(self):
        settings = self.root / "hug.layout.toml"
        change = {"layout": "sidebar", "order": []}
        with self.launch(".") as url:
            for filename in (self.file, self.root / "more.py", settings):
                review = api(url, "adaptive_layout", **change)
                old = filename.read_bytes() if filename.exists() else None
                filename.write_bytes(b"# external edit")
                for _ in range(2):
                    api(
                        url,
                        "adaptive_layout",
                        digest=review["digest"],
                        status=409,
                        **change,
                    )
                    self.assertEqual(filename.read_bytes(), b"# external edit")
                if old is None:
                    filename.unlink()
                else:
                    filename.write_bytes(old)
            api(url, "adaptive_layout", layout="grid", order=[0, 0], status=409)
            api(url, "adaptive_layout", layout="grid", order=[999], status=409)
            self.assertFalse(settings.exists())

    def test_stale_order_can_be_reset_and_no_op_creates_nothing(self):
        settings = self.root / "hug.layout.toml"
        reset = {"layout": "auto", "order": []}
        with self.launch(".") as url:
            api(url, "adaptive_layout", status=409, **reset)
            self.assertFalse(settings.exists())
            settings.write_bytes(
                b'# preserve\r\n[project]\r\norder = ["file.py:old"]\r\n'
            )
            self.assertIn("hug.layout.toml", api(url, "rescan")["adaptive"]["warning"])
            review = api(url, "adaptive_layout", **reset)
            api(url, "adaptive_layout", digest=review["digest"], **reset)
            self.assertEqual(
                settings.read_bytes(), b"# preserve\r\n[project]\r\norder = []\r\n"
            )
            self.assertIsNone(api(url, "rescan")["adaptive"]["warning"])

    def test_private_authored_page_keeps_precedence(self):
        self.file.write_bytes(
            SHIPPING
            + b'\nimport hug\n@hug.page("/")\ndef _home(): return hug.heading("Home")\n'
        )
        with self.launch(".") as url:
            self.assertNotIn("adaptive", api(url, "project"))
            api(url, "adaptive_layout", layout="stack", order=[], status=409)

    def test_inheritance_is_independent_of_discovery_order_and_reopens(self):
        package = self.root / "east" / "tools"
        package.mkdir(parents=True)
        source = package / "fees.py"
        source.write_bytes(SENTINEL + SHIPPING)
        path = "east/tools/fees.py"
        settings = self.root / "hug.layout.toml"
        original = (
            b"# unrelated\r\n[project]\r\nlayout = 'stack'\r\n"
            b"order = ['file.py:sum', 'east/tools/fees.py:sum']\r\n"
        )
        settings.write_bytes(original)
        with self.launch(".") as url:

            def view(scope):
                return api(url, "adaptive_scope", scope=scope)["adaptive"]

            def change(scope, layout, order):
                payload = {"scope": scope, "layout": layout, "order": order}
                review = api(url, "adaptive_layout", **payload)
                self.assertIn("hug.layout.toml", review["diff"])
                api(url, "adaptive_layout", **payload, digest=review["digest"])
                api(url, "rescan")
                self.assertTrue(settings.read_bytes().startswith(original))
                current = view(scope)
                self.assertEqual(review["adaptive"]["entries"], current["entries"])
                self.assertEqual(current["history"], "undo")
                return current

            app = view("project")
            self.assertEqual(
                {s["scope"]: s["count"] for s in app["scopes"]},
                {"project": 4, "file.py": 2, "east": 2, "east/tools": 2, path: 2},
            )
            module = view(path)
            revision = app["scope_revision"]
            compact = api(url, "adaptive_scope", scope=path, scope_revision=revision)
            self.assertNotIn("scopes", compact["adaptive"])
            self.assertEqual(compact["adaptive"] | {"scopes": app["scopes"]}, module)
            api(
                url, "adaptive_scope", scope=path, scope_revision="obsolete", status=409
            )
            api(
                url,
                "adaptive_scope",
                scope="unknown",
                scope_revision=revision,
                status=409,
            )
            self.assertEqual(module["layout"], "stack")
            self.assertEqual(module["preference"], "inherit")
            self.assertEqual(module["order"], [])
            self.assertEqual(
                module["origins"],
                {
                    "layout": "project",
                    "layout_reason": "Set by hug.layout.toml to stack.",
                    "order": ["project"],
                    "organization": {"groups": {}, "hidden": []},
                },
            )
            self.assertEqual(module["entries"][0]["name"], "sum")
            first = module["entries"][1]["target"]
            change("east", "sidebar", [first])
            inherited = view(path)
            self.assertEqual(
                inherited["origins"],
                {
                    "layout": "east",
                    "layout_reason": "Set by hug.layout.toml to sidebar.",
                    "order": ["project", "east"],
                    "organization": {"groups": {}, "hidden": []},
                },
            )
            self.assertEqual(inherited["entries"][0]["target"], first)
            self.assertEqual(view("file.py")["layout"], "stack")
            automatic = change(path, "auto", [])
            self.assertEqual(automatic["layout"], "grid")
            self.assertEqual(automatic["preference"], "auto")
            self.assertEqual(automatic["origins"]["layout"], path)
            restored = change(path, "inherit", [])
            self.assertEqual(restored["origins"], inherited["origins"])
            self.assertEqual(restored["layout"], "sidebar")
            change("east/tools", "grid", [])
            self.assertEqual(view(path)["origins"]["layout"], "east/tools")
        source.write_bytes(source.read_bytes() + b"\ndef extra(x: int): return x\n")
        with self.launch(".") as url:
            reopened = api(url, "adaptive_scope", scope=path)["adaptive"]
            self.assertEqual(reopened["layout"], "grid")
            self.assertEqual(
                [entry["name"] for entry in reopened["entries"]],
                ["calculate_shipping", "sum", "extra"],
            )
            self.assertEqual(reopened["origins"]["layout"], "east/tools")
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((package / "imported").exists())

    def test_package_named_project_or_ending_in_py_is_not_a_module(self):
        folder = self.root / "project" / "rates.py"
        folder.mkdir(parents=True)
        (folder / "tools.py").write_bytes(SENTINEL + SHIPPING)
        with self.launch(".") as url:
            for path in ("project", "project/rates.py"):
                scope = path + ":"
                group = api(url, "adaptive_scope", scope=scope)["adaptive"]
                self.assertEqual(group["scope"], scope)
                self.assertEqual(len(group["entries"]), 2)
                review = api(
                    url, "adaptive_layout", scope=scope, layout="stack", order=[]
                )
                self.assertIn(f'[packages."{path}"]', review["diff"])
                self.assertNotIn(f'"{scope}"', review["diff"])
            self.assertEqual(
                len(api(url, "adaptive_scope", scope="project")["adaptive"]["entries"]),
                4,
            )

    def test_approval_cannot_move_to_a_sibling_scope(self):
        folder = self.root / "tools"
        folder.mkdir()
        (folder / "app.py").write_bytes(SENTINEL + SHIPPING)
        change = {"layout": "stack", "order": []}
        with self.launch(".") as url:
            for scope in (
                "missing",
                "../tools",
                "tools/../file.py",
                str(self.file),
                "tools\\app.py",
            ):
                api(url, "adaptive_scope", scope=scope, status=409)
                api(url, "adaptive_layout", scope=scope, status=409, **change)
            entry = api(url, "adaptive_scope", scope="file.py")["adaptive"]["entries"][
                0
            ]
            api(
                url,
                "adaptive_layout",
                scope="tools",
                layout="grid",
                order=[entry["target"]],
                status=409,
            )
            token = api(url, "adaptive_layout", scope="tools", **change)["digest"]
            for scope in ("file.py", "tools"):
                api(
                    url,
                    "adaptive_layout",
                    scope=scope,
                    digest=token,
                    status=409,
                    **change,
                )
            self.assertFalse((self.root / "hug.layout.toml").exists())
        for scope in ("file.py", "file.py:sum"):
            with self.launch(scope) as url:
                api(url, "adaptive_scope", scope="tools", status=409)
                api(url, "adaptive_layout", scope="tools", status=409, **change)

    def test_explicit_file_ignores_sibling_order_and_reads_local_layout(self):
        (self.root / "hug.layout.toml").write_text(
            '[project]\nlayout="stack"\norder=["unrelated.py:other","file.py:sum"]\n'
            '[modules."file.py"]\nlayout="sidebar"\n',
            encoding="utf-8",
        )
        with self.launch("file.py") as url:
            model = api(url, "project")["adaptive"]
            self.assertEqual(model["layout"], "sidebar")
            self.assertEqual(model["entries"][0]["name"], "sum")
            self.assertFalse(model["editable"])
            self.assertIsNone(model["warning"])
            self.assertNotIn("unrelated", str(model))

    def test_run_approval_is_for_one_module_and_one_exact_revision(self):
        package = self.root / "sales"
        package.mkdir()
        module = package / "quote.py"
        module.write_bytes(SENTINEL + SHIPPING)
        name = "sales/quote.py"
        with self.launch(".") as url:
            self.assertIsNone(api(url, "project")["adaptive"]["run_scope"])
            self.assertEqual(
                api(url, "adaptive_scope", scope=name)["adaptive"]["run_scope"], name
            )
            for invalid in (
                "sales",
                "project",
                "../file.py",
                "__init__.py",
                "sales/../file.py",
            ):
                api(
                    url, "adaptive_run_review", scope=invalid, surface="web", status=409
                )
            api(url, "adaptive_run_review", scope=name, surface="dev", status=409)

            def review(surface="web"):
                info = api(url, "adaptive_run_review", scope=name, surface=surface)
                self.assertEqual(info["kind"], surface)
                self.assertEqual(info["file"], name)
                self.assertEqual(info["name"], "sales.quote")
                self.assertEqual(info["functions"], ["calculate_shipping", "sum"])
                self.assertNotIn(str(self.root), str(info))
                return {"scope": name, "approval": info["approval"], "trust": True}

            for invalid in (
                {"trust": False},
                {"scope": "file.py"},
                {"approval": "wrong"},
            ):
                approved = review()
                api(url, "adaptive_run", **(approved | invalid), status=409)
                api(url, "adaptive_run", **approved, status=409)
            for path in (
                module,
                package / "__init__.py",
                module.with_suffix(".hug.toml"),
                self.root / "hug.layout.toml",
            ):
                original = path.read_bytes() if path.exists() else None
                for surface in ("native", "web"):
                    approved = review(surface)
                    path.write_bytes((original or b"") + b"\n# changed\n")
                    api(url, "adaptive_run", **approved, status=409)
                    if original is None:
                        path.unlink()
                    else:
                        path.write_bytes(original)
                    api(url, "adaptive_run", **approved, status=409)
            approved = review()
            api(url, "rescan")
            api(url, "adaptive_run", **approved, status=409)
            self.assertFalse(api(url, "runstatus")["running"])
            self.assertFalse(list(self.root.rglob("imported")))

    def test_approved_web_module_uses_saved_order_without_importing_siblings(self):
        package = self.root / "sales"
        package.mkdir()
        module = package / "quote.py"
        module.write_bytes(
            b'from pathlib import Path\nPath(__file__).with_name("selected").touch()\n'
            + SHIPPING
        )
        (self.root / "hug.layout.toml").write_text(
            '[packages."sales"]\norder=["sales/quote.py:sum"]\nlayout="stack"\n',
            encoding="utf-8",
        )
        name = "sales/quote.py"
        with self.launch(".") as url:
            review = api(url, "adaptive_run_review", scope=name, surface="web")
            self.assertEqual(review["functions"], ["sum", "calculate_shipping"])
            self.assertFalse((package / "selected").exists())
            approved = {"scope": name, "approval": review["approval"], "trust": True}
            result = api(url, "adaptive_run", **approved)
            self.assertEqual(api(url, "runstatus"), result)
            self.assertNotIn("approval", result)
            self.assertTrue((package / "selected").exists())
            self.assertFalse((self.root / "imported").exists())
            html, _ = request(urlsplit(result["url"]))
            self.assertIn('data-layout="stack"', html)
            self.assertLess(html.index('name="number1"'), html.index('name="weight"'))
            api(url, "adaptive_layout", layout="grid", order=[], status=409)
            api(url, "stop", id=result["id"])
            api(url, "adaptive_run", **approved, status=409)
            self.assertFalse(api(url, "runstatus")["running"])
        with self.launch("file.py:sum") as url:
            api(url, "adaptive_run_review", scope="file.py", surface="web", status=409)
        self.assertFalse((self.root / "imported").exists())

    def test_explicit_file_review_does_not_scan_unrelated_pages(self):
        (self.root / "pages.py").write_bytes(
            SENTINEL
            + b'import hug\n@hug.page("/")\ndef home(): return hug.heading("Hi")\n'
        )
        with self.launch("file.py") as url:
            review = api(url, "adaptive_run_review", scope="file.py", surface="web")
            self.assertEqual(review["functions"], ["calculate_shipping", "sum"])
        self.assertFalse((self.root / "imported").exists())

    def test_unlisted_authored_page_precedes_plain_sibling_on_open_and_refresh(self):
        other = self.root / "pages.py"
        private = (
            SENTINEL
            + b'import hug\n@hug.page("/")\ndef _home(): return hug.heading("Home")\n'
        )
        with self.launch(".") as url:
            self.assertEqual(api(url, "project")["adaptive"]["layout"], "grid")
            other.write_bytes(private)
            self.assertNotIn("adaptive", api(url, "rescan"))
            api(url, "adaptive_run_review", scope="file.py", surface="web", status=409)
        with self.launch(".") as url:
            project = api(url, "project")
            self.assertNotIn("adaptive", project)
            self.assertNotIn("_home", str(project))
            other.unlink()
            self.assertEqual(api(url, "rescan")["adaptive"]["layout"], "grid")
        self.assertFalse((self.root / "imported").exists())

    def test_page_precedence_and_hidden_details(self):
        other = self.root / "actions.py"
        other.write_bytes(
            SENTINEL
            + b'def blocked(_owner: str="PRIVATE_DATA"): "PRIVATE_DOC"\ndef _internal(): pass\n'
        )
        with self.launch(".") as url:
            view = api(url, "project")
            self.assertNotIn("_internal", str(view))
            self.assertNotIn("PRIVATE_DATA", str(view))
            self.assertNotIn("PRIVATE_DOC", str(view))
            entry = next(
                e for e in view["adaptive"]["entries"] if e["name"] == "blocked"
            )
            self.assertFalse(entry["eligible"])
            self.assertTrue(entry["reason"])
            other.write_bytes(
                SENTINEL
                + b'import hug\n@hug.page("/")\ndef home(): return hug.heading("Page")\n'
            )
            self.assertNotIn("adaptive", api(url, "rescan"))
        self.assertFalse((self.root / "imported").exists())


if __name__ == "__main__":
    unittest.main()
