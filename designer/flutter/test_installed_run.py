"""Run with a disposable, installed Flutter studio, hug and hug-flutter pair."""

import os
import re
import tempfile
import unittest
from pathlib import Path

from hug_studio.launch import EDITOR, Forms, Session, StudioError, session_args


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
