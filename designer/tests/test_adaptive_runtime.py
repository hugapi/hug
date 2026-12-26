"""Exercise static adaptive discovery through the installed editor."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import EXAMPLES, HUG, api, server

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
                self.assertEqual(view["order"], [1, 0])
                self.assertEqual(view["preference"], "stack")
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
