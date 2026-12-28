"""Run with a disposable, installed Flutter studio, hug and hug-flutter pair."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from hug_studio.launch import CLI, EDITOR, Forms, Session, StudioError, session_args


class ShippingPresentation(unittest.TestCase):
    def test_core_reads_reviewed_edit_and_reset_after_reopen(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder)
        source = Path("file.py")
        original = (
            b'from pathlib import Path\nPath("imported").touch()\n\n'
            b"def calculate_shipping(weight: float, international: bool = False):\n"
            b"    # Rates include packaging.\n"
            b"    return weight * (4.5 if international else 1.25)\n"
        )
        source.write_bytes(original)
        settings = source.with_suffix(".hug.toml")
        name = "calculate_shipping"
        edit = {
            "button": "Get quote",
            "order": ["international", "weight"],
            "fields": {
                "weight": {"label": "Weight (kg)", "hint": "Include packaging."}
            },
        }

        def button():
            output = subprocess.check_output(
                [CLI, "inspect", name, "--presentation", "--json"], timeout=10
            )
            return json.loads(output)["presentation"]["button"]

        default = button()
        for target, before, after in [(name, {}, edit), (".", edit, {})]:
            with Session(EDITOR, session_args(target), native=True) as session:
                call = Forms(session, directory=target == ".").request
                self.assertEqual(call("project")["targets"][0]["name"], name)
                opened = call("open", target=0)
                self.assertEqual(opened["overrides"], before)
                draft = {
                    "target": 0,
                    "revision": opened["revision"],
                    "overrides": after,
                }
                previous = settings.read_bytes() if settings.exists() else None
                plan = call("review", **draft)
                self.assertIn("Get quote", plan["diff"])
                with self.assertRaises(StudioError):
                    call("save", digest="0" * 64, **draft)
                self.assertEqual(
                    settings.read_bytes() if settings.exists() else None, previous
                )
                saved = call("save", digest=plan["digest"], **draft)
                self.assertEqual(saved["overrides"], after)
            self.assertEqual(
                button(),
                {"source": settings.name, "value": "Get quote"} if after else default,
            )
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(Path("imported").exists())


class ReviewedRun(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        cwd = Path.cwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(temp)
        self.source = Path("file.py")
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def shipping(weight: float):\n    return weight * 1.25\n"
        )
        session = self.enterContext(
            Session(EDITOR, session_args("file.py:shipping"), native=True)
        )
        self.call = Forms(session).request
        self.call("project")
        opened = self.call("open", target=0)
        self.identity = {"target": 0, "revision": opened["revision"]}

    def review(self):
        return self.call("runreview", surface="flutter_web", **self.identity)

    def start(self, review, **extra):
        return self.call("run", approval=review["approval"], **extra, **self.identity)

    def test_review_is_not_authority(self):
        for surface in ("web", "native", "dev"):
            with self.assertRaises(StudioError):
                self.call("runreview", surface=surface, **self.identity)
        review = self.review()
        with self.assertRaises(StudioError):
            self.start(review, trust=False)
        self.source.write_text(self.source.read_text() + "# changed\n")
        with self.assertRaises(StudioError):
            self.start(review, trust=True)
        self.assertFalse(Path("imported").exists())

    def test_explicit_run_and_stop(self):
        review = self.review()
        self.assertEqual(review["kind"], "flutter_web")
        self.assertFalse(Path("imported").exists())
        result = self.start(review, trust=True)
        self.assertTrue(Path("imported").exists())
        self.assertTrue(result["running"])
        self.assertTrue(
            re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/#[a-f0-9]{64}", result["url"])
        )
        self.assertFalse(self.call("stop", id=result["id"])["running"])
        with self.assertRaises(StudioError):
            self.start(review, trust=True)


if __name__ == "__main__":
    unittest.main()
