"""Explicit picker refresh on the installed editor, with import tripwires."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    DIRECT,
    HUG,
    NAME,
    TRIPWIRE,
    api,
    protocol_args,
    server,
    source_argument,
)

ADDED = b"""from pathlib import Path
Path("imported-later").touch()

def quote(amount: float):
    Path("called-later").touch()
    return amount
"""
PAGE = b"""import hug

@hug.page("/shipping")
def calculate_shipping():
    return hug.heading("Shipping")
"""


class RescanRuntime(unittest.TestCase):
    def setUp(self):
        self.project = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Catalog refresh "))
        )
        self.source = self.project / "file.py"
        self.source.write_bytes(TRIPWIRE)
        self.other = self.project / "earlier.py"

    def editor(self, selection="."):
        if DIRECT:
            args = ["--project", source_argument(self.project)]
            if selection != ".":
                args = ["--source", source_argument(self.source)]
                if ":" in selection:
                    args.extend(["--function", NAME])
            return server(
                self.project,
                Path(DIRECT).resolve(),
                *args,
                "--hug",
                HUG,
                *protocol_args(),
                "--no-open",
            )
        return server(
            self.project, HUG, "design", selection, "--no-open", python=sys.executable
        )

    def disk(self):
        return {path.name: path.read_bytes() for path in self.project.iterdir()}

    def test_public_changes_preserve_indices_and_a_renamed_selection_stays_closed(self):
        with self.editor() as url:
            start = api(url, "project")
            self.other.write_bytes(ADDED)
            self.assertEqual(api(url, "project"), start)
            listed = api(url, "rescan")
            self.assertEqual(listed["targets"][0], start["targets"][0])
            self.assertEqual(listed["added"], [1])
            self.assertEqual(api(url, "open", target=1)["name"], "quote")
            self.source.write_bytes(PAGE)
            page = api(url, "rescan")
            self.assertEqual(page["updated"], [0])
            self.assertEqual(page["targets"][0]["surfaces"], ["page"])
            self.assertEqual(api(url, "open", target=0)["page"]["route"], "/shipping")

            renamed = PAGE.replace(NAME.encode(), b"shipping_page")
            self.source.write_bytes(renamed)
            self.other.write_bytes(b"__all__ = []\n" + ADDED)
            changed = api(url, "rescan")
            self.assertEqual(changed["removed"], [0, 1])
            self.assertEqual(changed["added"], [2])
            for target in changed["removed"]:
                self.assertTrue(changed["targets"][target]["removed"])
                api(url, "open", target=target, status=409)
                api(url, "status", target=target, status=409)
            self.assertEqual(api(url, "open", target=2)["name"], "shipping_page")

            self.source.write_bytes(TRIPWIRE)
            restored = api(url, "rescan")
            self.assertEqual(restored["added"], [0])
            self.assertEqual(restored["removed"], [2])
            self.assertEqual(restored["targets"][0], start["targets"][0])
            self.assertNotIn("canary", json.dumps(restored))
        self.assertEqual(
            self.disk(),
            {"file.py": TRIPWIRE, "earlier.py": b"__all__ = []\n" + ADDED},
        )

    def test_filename_and_qualified_function_launch_never_list_another_file(self):
        for selection, expected in (
            ("file.py", [NAME, "quote"]),
            (f"file.py:{NAME}", [NAME]),
        ):
            self.source.write_bytes(TRIPWIRE)
            with self.subTest(selection=selection), self.editor(selection) as url:
                self.other.write_bytes(b"def unselected(): pass\n")
                self.source.write_bytes(TRIPWIRE + ADDED)
                api(url, "rescan", status=400, path=".")
                items = api(url, "rescan")["targets"]
                self.assertEqual([item["name"] for item in items], expected)
                self.source.unlink()
                self.assertEqual(api(url, "rescan")["removed"], list(range(len(items))))
                self.source.write_bytes(TRIPWIRE)
                self.assertEqual(api(url, "rescan")["added"], [0])
                self.assertEqual(api(url, "open", target=0)["name"], NAME)
        self.assertEqual(
            self.disk(),
            {"file.py": TRIPWIRE, "earlier.py": b"def unselected(): pass\n"},
        )

    def test_body_only_edit_invalidates_another_tabs_save_without_an_index_change(self):
        with self.editor() as url:
            original = api(url, "open", target=0)
            draft = {
                "target": 0,
                "revision": original["revision"],
                "overrides": {"button": "Review cost"},
            }
            review = api(url, "review", **draft)
            changed = TRIPWIRE.replace(b"called", b"latest")
            self.source.write_bytes(changed)
            catalog = api(url, "rescan")
            for key in ("added", "updated", "removed"):
                self.assertEqual(catalog[key], [])
            status = api(url, "status", target=0)
            self.assertNotEqual(status["revision"], original["revision"])
            api(url, "save", status=409, digest=review["digest"], **draft)
            self.assertEqual(self.disk(), {"file.py": changed})
            self.source.unlink()
            self.assertEqual(api(url, "rescan")["removed"], [0])
            api(url, "save", status=409, digest=review["digest"], **draft)
            self.assertEqual(self.disk(), {})

    @unittest.skipIf(DIRECT, "Trusted Run requires the installed Hug sibling")
    def test_approval_needs_a_visible_page_but_an_active_worker_can_always_stop(self):
        self.source.unlink()
        nested = self.project / "nested"
        nested.mkdir()
        module = nested / "site_page.py"
        module.write_bytes(PAGE)
        mask = nested / "pyvenv.cfg"
        with self.editor() as url:
            revision = api(url, "open", target=0)["revision"]
            selected = {"target": 0, "revision": revision}
            review = api(url, "runreview", **selected)
            self.assertEqual(review["kind"], "dev")
            mask.write_bytes(b"home = unused\n")
            self.assertEqual(api(url, "rescan")["removed"], [0])
            api(
                url,
                "run",
                **selected,
                approval=review["approval"],
                trust=True,
                status=409,
            )
            self.assertFalse(api(url, "runstatus")["running"])
            mask.unlink()
            self.assertEqual(api(url, "rescan")["added"], [0])
            self.assertEqual(api(url, "open", target=0)["revision"], revision)

            # A second tab can hide and restore the same file before the
            # approving tab even attempts a start. No request used the token.
            review = api(url, "runreview", **selected)
            mask.write_bytes(b"home = unused\n")
            self.assertEqual(api(url, "rescan")["removed"], [0])
            mask.unlink()
            self.assertEqual(api(url, "rescan")["added"], [0])
            self.assertEqual(api(url, "open", target=0)["revision"], revision)
            api(
                url,
                "run",
                **selected,
                approval=review["approval"],
                trust=True,
                status=409,
            )
            self.assertFalse(api(url, "runstatus")["running"])
            review = api(url, "runreview", **selected)
            self.other.write_bytes(b"def unrelated(): pass\n")
            self.assertEqual(api(url, "rescan")["added"], [1])
            self.other.unlink()
            self.assertEqual(api(url, "rescan")["removed"], [1])
            self.assertEqual(module.read_bytes(), PAGE)
            running = api(
                url, "run", **selected, approval=review["approval"], trust=True
            )
            try:
                mask.write_bytes(b"home = unused\n")
                self.assertEqual(api(url, "rescan")["removed"], [0])
                self.assertEqual(api(url, "runstatus"), running)
            finally:
                stopped = api(url, "stop", id=running["id"])
                self.assertFalse(stopped["running"])
        self.assertEqual(module.read_bytes(), PAGE)

    def test_a_failed_directory_scan_publishes_no_partial_results(self):
        with self.editor() as url:
            start = api(url, "project")
            self.other.write_bytes(ADDED)
            problem = self.project / "later.py"
            problem.write_bytes(b"def unfinished(  # private-canary\n")
            diagnostic = api(url, "rescan", status=409)
            self.assertNotIn("private-canary", diagnostic)
            self.assertEqual(api(url, "project"), start)
            problem.write_bytes(b"def _helper(): pass\n")
            self.assertEqual(api(url, "rescan")["added"], [1])
            self.assertEqual(api(url, "open", target=1)["name"], "quote")
        self.assertEqual(
            self.disk(),
            {
                "file.py": TRIPWIRE,
                "earlier.py": ADDED,
                "later.py": b"def _helper(): pass\n",
            },
        )


if __name__ == "__main__":
    unittest.main()
