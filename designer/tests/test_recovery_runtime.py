"""Reopen an interrupted single-file save with the installed editor."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, TRIPWIRE, Project, api, server

STAGE = ".guibuilder-123456789012345678901234567890aB.tmp"
PRIVATE = b"# ../unrelated.py private-canary\n\x00\xff"
BUTTON = {"button": "Get rates"}


class RecoveryRuntime(Project):
    def setUp(self):
        super().setUp()
        self.source.write_bytes(TRIPWIRE)
        self.stage = self.project / STAGE
        self.backup = Path(self.enterContext(tempfile.TemporaryDirectory())) / STAGE

    def editor(self, selection="."):
        return server(
            self.project, HUG, "design", selection, "--no-open", python=sys.executable
        )

    def review(self, url):
        current = api(url, "open", target=0)
        draft = {
            "target": 0,
            "revision": current["revision"],
            "overrides": current["overrides"] | BUTTON,
        }
        return draft | {"digest": api(url, "review", **draft)["digest"]}

    def test_reopen_requires_inspection_and_preserves_an_edit_before_retry(self):
        with self.editor() as url:
            reviewed = self.review(url)
            self.stage.write_bytes(PRIVATE)
            denial = api(url, "save", status=409, **reviewed)
            self.assertIn("interrupted", denial)
            self.assertNotIn("private-canary", denial)
            self.assertFalse(self.settings.exists())
        with self.editor() as url:
            project = api(url, "project")
            self.assertEqual(project["recovery"], [STAGE])
            self.assertNotIn("private-canary", json.dumps(project))
            self.assertEqual(self.stage.read_bytes(), PRIVATE)
            self.assertEqual(self.source.read_bytes(), TRIPWIRE)
            self.assertCountEqual(self.project.iterdir(), [self.stage, self.source])

            # Simulate a person checking both versions, preserving their
            # own work and moving the evidence into a private backup.
            hand_edit = b"# Hand edit\n[calculate_shipping]\ntitle='Quote'\n"
            self.settings.write_bytes(hand_edit)
            self.stage.rename(self.backup)
            self.assertEqual(api(url, "rescan")["recovery"], [])
            api(url, "save", **reviewed, status=409)
            self.assertEqual(self.settings.read_bytes(), hand_edit)
            saved = api(url, "save", **self.review(url))
            self.assertEqual(saved["overrides"], BUTTON | {"title": "Quote"})
        self.assertTrue(self.settings.read_bytes().startswith(hand_edit))
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])
        self.assertEqual(self.backup.read_bytes(), PRIVATE)

    def test_nested_stage_is_scoped_and_mismatched_names_are_ignored(self):
        nested = self.project / "pending"
        nested.mkdir()
        stage = nested / STAGE
        stage.write_bytes(PRIVATE)
        for name in ("notes.tmp", STAGE + ".bak", ".guibuilder-abc.tmp"):
            (self.project / name).write_bytes(PRIVATE)
        (self.project / STAGE).mkdir()
        with self.editor(self.source.name) as url:
            self.assertEqual(api(url, "project")["recovery"], [])
        with self.editor() as url:
            self.assertEqual(
                api(url, "project")["recovery"], [str(stage.relative_to(self.project))]
            )
            api(url, "save", status=409, **self.review(url))
            self.assertFalse(self.settings.exists())
            stage.rename(self.backup)
            self.assertEqual(api(url, "rescan")["recovery"], [])
            self.assertEqual(self.backup.read_bytes(), PRIVATE)

    def test_pending_stage_blocks_approved_run_and_entire_page_save(self):
        # Use only this known, inert fixture for the explicit run decision.
        page = b'import hug\n@hug.page("/")\ndef home(): return hug.heading("News")\n'
        self.source.write_bytes(page)
        with self.editor() as url:
            opened = api(url, "open", target=0)
            selected = {"target": 0, "revision": opened["revision"]}
            run = api(url, "runreview", **selected)
            edits = [{"op": "text", "path": [], "value": "Daily news"}]
            change = api(url, "layout", mode="review", edits=edits, **selected)
            self.stage.write_bytes(PRIVATE)
            message = api(
                url,
                "run",
                status=409,
                **selected,
                approval=run["approval"],
                trust=True,
            )
            self.assertIn("interrupted", message)
            self.assertFalse(api(url, "runstatus")["running"])
            api(
                url,
                "layout",
                mode="save",
                edits=edits,
                digest=change["digest"],
                status=409,
                **selected,
            )
            self.assertEqual(self.source.read_bytes(), page)
            self.assertEqual(self.stage.read_bytes(), PRIVATE)
            self.assertCountEqual(self.project.iterdir(), [self.stage, self.source])


if __name__ == "__main__":
    unittest.main()
