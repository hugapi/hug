"""Exercise the installed project picker through the private Explorer session."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, patch

from hug._flutter_explorer import _Session


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.session = _Session(Mock(), workspace=Mock())

    def guide(self):
        return self.session.respond({"action": "launcher"})

    def save(self, draft, **extra):
        return self.session.respond(
            dict(action="create_project", review=draft["review"], **extra)
        )

    def test_static_picker_and_exclusions(self):
        Path("shop").mkdir()
        Path("shop/__init__.py").touch()
        Path("shop/cart.py").write_text("def cart(): pass")
        Path("hidden.py").touch()
        Path("hug.layout.toml").write_text('[project]\nexcluded_modules=["hidden.py"]')
        Path("app.py").write_text('open("ran", "w")\ndef greet(): pass')
        draft = self.guide()
        self.assertEqual({item["name"] for item in draft["projects"]}, {"app", "shop"})
        self.assertFalse(Path("ran").exists())
        self.session.workspace.request.assert_not_called()

    def test_review_exclusive_create_and_reopen(self):
        draft = self.guide()
        path = Path(draft["file"])
        self.assertFalse(path.exists())
        self.assertIn("error", self.save(draft, path="../escape.py"))
        self.assertIn("error", self.save(draft))
        draft = self.guide()
        self.assertEqual(self.save(draft), {"saved": path.name})
        self.assertEqual(path.read_text(), draft["create"])
        self.assertIn("error", self.save(draft))
        self.assertEqual(self.guide()["projects"][0]["name"], path.stem)
        path.write_text("keep")
        self.assertIn("exists", self.save(self.guide())["error"])
        self.assertEqual(path.read_text(), "keep")

    def test_no_client_paths_or_ambient_access(self):
        self.assertIn(
            "error", self.session.respond({"action": "launcher", "root": "/"})
        )
        explorer = Mock()
        explorer.request.return_value = {"error": "unknown"}
        self.assertIn("error", _Session(explorer).respond({"action": "launcher"}))
        with patch("hug._launcher.catalog", side_effect=OSError("private")):
            draft = self.guide()
            self.assertIn("notice", draft)
            self.assertNotIn("private", str(draft))
