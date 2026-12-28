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

    def select(self, module, name=""):
        return self.session.respond(
            {"action": "launcher", "module": module, "name": name}
        )

    def test_project_search_to_static_form_and_refresh(self):
        Path("shop").mkdir()
        Path("shop/__init__.py").write_text('open("parent", "w")')
        path = Path("shop/cart.py")
        path.write_text('''open("imported", "w")
def quote(weight: float, count: int = 1) -> float:
    """Estimate postage."""
    open("ran", "w")
    return weight * count
''')
        self.assertEqual(self.select("shop")["modules"], ["shop.cart"])
        matches = self.session.respond({"action": "launcher", "query": "quote"})
        self.assertEqual(matches["matches"][0]["module"], "shop.cart")
        self.assertEqual(self.select("shop.cart")["functions"][0]["name"], "quote")
        view = self.select("shop.cart", "quote")
        self.assertEqual(view["doc"], "Estimate postage.")
        self.assertEqual(view["fields"][0]["control"], "number")
        self.assertEqual(view["fields"][1]["default"], "1")
        self.assertEqual(
            view["commands"],
            {
                "Inspect": "hug inspect shop/cart.py:quote --types",
                "Browse": "hug ui --project-browser . --package shop",
            },
        )
        path.write_text(path.read_text().replace("count: int = 1", "count: int = 2"))
        self.assertNotEqual(
            self.select("shop.cart", "quote")["revision"], view["revision"]
        )
        path.unlink()
        self.assertIn("error", self.select("shop.cart", "quote"))
        self.assertFalse(
            any(Path(marker).exists() for marker in ("ran", "imported", "parent"))
        )
        self.session.workspace.request.assert_not_called()

    def test_picker_exclusions_and_no_caller_commands(self):
        Path("hidden.py").write_text("def quote(): pass")
        Path("hug.layout.toml").write_text('[project]\nexcluded_modules=["hidden.py"]')
        Path("other.py").write_text('def account(password: str = "private"): pass')
        for module, name in [
            ("hidden", "quote"),
            ("../hidden", ""),
            ("other", "account; exit"),
            ("other", []),
            ("", ""),
        ]:
            self.assertIn("error", self.select(module, name))
        self.assertIn(
            "error",
            self.session.respond(
                {
                    "action": "launcher",
                    "module": "other",
                    "name": "account",
                    "command": "run",
                }
            ),
        )
        self.assertFalse(
            self.session.respond({"action": "launcher", "query": "quote"})["matches"]
        )
        account = self.select("other", "account")
        self.assertNotIn("private", str(account))
        self.assertNotIn("Desktop", account["commands"])

    def test_only_successful_local_saves_remember_names(self):
        self.save(self.guide())
        target = "hello_hug.py:greet"
        view = self.select("hello_hug", "greet")
        self.assertEqual(view["commands"]["Desktop"], f"hug ui {target}")
        self.assertEqual(view["commands"]["Browser"], f"hug web {target}")
        self.assertEqual(view["commands"]["Terminal"], f"hug tui {target}")
        request = {
            "op": "save_function",
            "name": "compute",
            "parameters": {"0": "private"},
        }
        self.session.workspace.request.return_value = {"ok": False, "error": "denied"}
        message = {"action": "workspace", "request": request}
        self.session.respond(message)
        self.assertEqual(
            self.guide()["saved_functions"], [{"module": "hello_hug", "name": "greet"}]
        )
        Path("report.py").write_text("def compute(): pass")
        self.session.workspace.request.return_value = {"ok": True, "saved": "report.py"}
        self.session.respond(message)
        self.assertEqual(
            self.guide()["saved_functions"][0], {"module": "report", "name": "compute"}
        )
        self.assertNotIn("private", str(self.guide()))
        Path("report.py").unlink()
        self.assertEqual(len(self.guide()["saved_functions"]), 1)
        self.session = _Session(Mock(), workspace=Mock())
        self.assertEqual(self.guide()["saved_functions"], [])

    def test_saved_adaptation_is_reviewable_without_replaying(self):
        from hug._explorer import Explorer

        self.session = _Session(Explorer("math.sqrt"), workspace=Mock())
        self.session.respond({"action": "describe", "module": "math"})
        draft = self.session.respond(
            {"action": "adapt", "module": "math", "symbol": "sqrt"}
        )
        self.session.respond({"action": "save_adapt", "review": draft["review"]})
        (saved,) = self.guide()["saved_functions"]
        self.assertEqual(saved, {"module": "math_sqrt", "name": draft["function"]})
        self.assertIn("fields", self.select(**saved))
        self.session.workspace.request.assert_not_called()

    def test_preview_uses_only_checked_example_inputs(self):
        source = Path("postage.py")
        source.write_text('''open("imported", "w")
def cost(weight: int):
    """Estimate postage.
    >>> cost(9007199254740993)
    99998
    """
    open("ran", "w")
    return weight
''')
        view = self.select("postage", "cost")
        self.assertEqual(
            view["examples"], [{"name": None, "inputs": '{"weight": 9007199254740993}'}]
        )
        self.assertNotIn("99998", str(view))
        source.write_text(source.read_text().replace("weight", "password"))
        self.assertFalse(self.select("postage", "cost").get("examples"))
        self.assertFalse(Path("ran").exists())
        self.assertFalse(Path("imported").exists())
