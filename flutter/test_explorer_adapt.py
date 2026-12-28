"""Static review and exclusive creation through the private explorer bridge."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, patch

from hug._explorer import Explorer
from hug._flutter_explorer import _Session


class AdaptationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.session = _Session(Explorer("math.sqrt"), workspace=Mock())
        self.describe = {"action": "describe", "module": "math"}
        self.preview = dict(self.describe, action="adapt", symbol="sqrt")
        self.session.respond(self.describe)
        self.path = Path("math_sqrt.py")

    def save(self, draft, **extra):
        return self.session.respond(
            dict(action="save_adapt", review=draft["review"], **extra)
        )

    def test_no_run_on_preview_and_only_save_exact_review(self):
        with patch("hug._explorer.subprocess.run") as launch:
            first = self.session.respond(self.preview)
            self.assertFalse(self.path.exists())
            self.assertIn("error", self.save(first, source="unexpected"))
            draft = self.session.respond(dict(self.preview, conversion="text"))
            self.assertIn("_text(", draft["source"])
            self.assertEqual(self.save(draft)["saved"], self.path.name)
            self.assertEqual(self.path.read_text(), draft["source"])
            self.assertIn("error", self.save(draft))
            launch.assert_not_called()
        self.session.workspace.request.assert_not_called()

    def test_cancel_change_and_conflict(self):
        draft = self.session.respond(self.preview)
        self.session.respond(self.describe)
        self.assertIn("error", self.save(draft))
        draft = self.session.respond(self.preview)
        with patch("hug._adapt._render", return_value="different"):
            self.assertIn("changed", self.save(draft)["error"])
        self.assertFalse(self.path.exists())
        draft = self.session.respond(self.preview)
        self.path.write_text("keep")
        self.assertIn("exists", self.save(draft)["error"])
        self.assertEqual(self.path.read_text(), "keep")

    def test_reject_unlisted_target_or_conversion(self):
        for options in ({"symbol": "../sqrt"}, {"conversion": "arbitrary"}):
            self.assertIn("error", self.session.respond({**self.preview, **options}))
        self.assertFalse(list(Path.cwd().iterdir()))


if __name__ == "__main__":
    unittest.main()
