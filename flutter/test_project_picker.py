"""Use the installed Rust catalog and loopback bridge in disposable local projects."""

import json
import runpy
import subprocess
import sys
import unittest
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
OPEN = bridge["OPEN"]
SOURCE = '''from pathlib import Path
Path("chosen").touch()
def quote(weight: float):
    """Estimate postage."""
    with Path("calls").open("a") as log:
        print(weight, file=log)
    return weight * 1.25
'''


class Picker(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.package = self.root / "shop"
        self.package.mkdir()
        self.init = self.package / "__init__.py"
        self.init.write_text('from pathlib import Path\nPath("parent").touch()\n')
        self.child = self.package / "billing.py"
        self.child.write_text(SOURCE)
        self.cli = Path(sys.executable).with_name("hug")

    def catalog(self, module):
        return json.loads(
            subprocess.check_output(
                [self.cli, "library", module, "--project", "--root", ".", "--json"],
                cwd=self.root,
            )
        )

    def unopened(self):
        for name in ["parent", "imported", "chosen", "calls"]:
            self.assertFalse((self.root / name).exists(), name)

    def browse(self, module):
        return self.send({"action": "browse", "module": module})["project"]

    def activation(self):
        selected = self.browse("shop.billing")
        self.assertEqual(selected["file"], "shop/billing.py")
        self.assertEqual(selected["initializers"], ["shop/__init__.py"])
        self.assertEqual(selected["sections"][0]["names"], ["quote"])
        return {"action": "activate", "review": selected["review"], "trusted": True}

    def test_rust_root_classification_ignores_non_source_directories(self):
        self.assertEqual(self.catalog("")["project_root"], "multiple")
        self.source.unlink()
        self.assertEqual(self.catalog("")["project_root"], "multiple")
        self.child.unlink()
        self.init.unlink()
        self.assertEqual(self.catalog("")["project_root"], "empty")
        self.source.write_text(SOURCE)
        self.assertEqual(self.catalog("")["project_root"], "single")
        self.unopened()

    def test_browse_search_confirm_and_submit_only_selected_tool(self):
        self.start(".")
        root = self.send(OPEN)["project"]
        self.assertEqual([m["name"] for m in root["modules"]], ["file", "shop"])
        self.assertEqual(self.browse("shop")["modules"][0]["name"], "shop.billing")
        search = self.send({"action": "search", "query": "quote"})["project"]
        self.assertEqual(
            {m["module"] for m in search["matches"]}, {"file", "shop.billing"}
        )
        self.assertNotIn("review", search)
        for bad in ["--inspect", "x/../billing", "_private", None, 123]:
            self.assertIn("error", self.send({"action": "browse", "module": bad}))
        self.assertIn("error", self.send({**self.activation(), "trusted": False}))
        self.assertIn("error", self.send({**self.activation(), "review": "other"}))
        grant = self.activation()
        self.browse("file")
        self.assertIn("error", self.send(grant))
        grant = self.activation()
        self.unopened()
        self.assertEqual(self.send(grant)["root"]["id"], "quote")
        self.assertTrue((self.root / "parent").exists())
        self.assertTrue((self.root / "chosen").exists())
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.root / "imported").exists())
        self.assertIn("error", self.send(grant))
        self.assertEqual(
            self.send({"action": "submit", "id": "quote", "values": {"weight": "10"}}),
            {"result": "12.5"},
        )
        self.assertEqual(self.calls.read_text(), "10.0\n")

    def test_changed_source_parent_order_and_presentation_revoke_selection(self):
        self.start(".")
        for path in (
            self.child,
            self.init,
            self.root / "hug.layout.toml",
            self.child.with_suffix(".hug.toml"),
        ):
            grant = self.activation()
            with path.open("a") as stream:
                stream.write("\n# changed\n")
            self.assertIn("changed", self.send(grant)["error"])
            self.unopened()
        grant = self.activation()
        (self.root / (".guibuilder-" + "d" * 32 + ".tmp")).touch()
        self.assertIn("error", self.send(grant))
        self.unopened()

    def test_page_wins_and_cli_only_module_cannot_be_activated(self):
        self.source.write_text(
            self.source.read_text()
            + '\nimport hug\n@hug.cli("status")\ndef status(): pass\n'
        )
        self.child.write_text(
            SOURCE
            + '\nimport hug\n@hug.page("/")\ndef home(): return hug.text("Welcome")\n'
        )
        self.start(".")
        self.assertNotIn("review", self.browse("file"))
        selected = self.browse("shop.billing")
        self.assertEqual(selected["capability"], "page")
        self.assertEqual(selected["sections"], [])
        self.unopened()
        opened = self.send(
            {"action": "activate", "review": selected["review"], "trusted": True}
        )
        self.assertEqual(opened["root"]["text"], "Welcome")
        self.assertIn("error", self.send(bridge["QUOTE"]))
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.root / "imported").exists())

    def test_failed_import_does_not_disclose_or_retry(self):
        self.child.write_text(SOURCE + '\nraise RuntimeError("private-canary")\n')
        self.start(".")
        grant = self.activation()
        self.unopened()
        self.assertNotIn("private-canary", self.send(grant)["error"])
        (self.root / "chosen").unlink()
        self.assertIn("error", self.send(grant))
        self.assertIn("error", self.send(OPEN))
        self.assertFalse((self.root / "chosen").exists())

    def test_direct_review_stale_refusal_and_nested_success(self):
        revision = self.catalog("shop.billing")["module_review"]
        self.init.write_text(self.init.read_text() + "# change\n")
        run = subprocess.run(
            [*self.command, "--project-review", revision, "shop/billing.py"],
            cwd=self.root,
            capture_output=True,
            check=False,
            timeout=5,
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn(b"changed", run.stderr)
        self.unopened()
        self.command.extend(
            ["--project-review", self.catalog("shop.billing")["module_review"]]
        )
        self.start("shop/billing.py")
        self.assertEqual(self.send(OPEN)["root"]["id"], "quote")
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
