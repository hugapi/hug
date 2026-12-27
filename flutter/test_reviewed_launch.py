"""Exercise reviewed module and page launches against the installed Rust catalog."""

import runpy
import sys
import unittest
from pathlib import Path

picker = runpy.run_path(str(Path(__file__).with_name("test_project_picker.py")))
bridge = picker["bridge"]
OPEN = picker["OPEN"]
PAGE = """from pathlib import Path
import hug
from members import identify
Path("imported").touch()


def save(note: str, *, _actor):
    Path("calls").write_text(_actor)
    return _actor


def recent(cursor=None, limit=1, *, _actor):
    with Path("reads").open("a") as log:
        print(_actor, file=log)
    return hug.Page([{"member": _actor}], None if cursor else _actor + "-next")


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    Path("opened").touch()
    return hug.column(hug.form(save), hug.table(recent, columns=["member"]))


@hug.page("/")
def home():
    Path("home").touch()
    return hug.text("Public")
"""

MEMBERS = """from pathlib import Path
Path("provider").touch()


def identify(request):
    member = {"first": "Kim", "second": "Jo"}.get(request.authorization)
    if not member or Path(member + ".revoked").exists():
        raise PermissionError
    return member
"""
STYLE = """[appearance."file.py:desk"]
version = 1
rules = { shared = { spacing = 8 } }
"""
DESIGN = """[modules."file.py"]
hidden = ["file.py:sum"]

[visual."file.py"]
version = 1
blocks = [
 {id = "controls", kind = "column", children = [
   {id = "hidden", kind = "tool", target = "file.py:sum"},
   {id = "visible", kind = "tool", target = "file.py:quote"},
 ]},
]
"""


class ReviewedLaunch(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send
    refuse = bridge["InstalledBridge"].refuse
    catalog = picker["Picker"].catalog

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.cli = Path(sys.executable).with_name("hug")
        self.layout = self.root / "hug.layout.toml"
        self.layout.write_text(DESIGN)

    def pin(self, *args):
        self.command.extend(
            ["--project-review", self.catalog("file")["module_review"], *args]
        )

    def desk(self, node="0.1", *inside, source=PAGE):
        self.source.write_text(source)
        (self.root / "members.py").write_text(MEMBERS)
        self.layout.write_text(STYLE)
        self.pin("--page", "/desk", "--sign-in", "--focus-node", node, *inside)

    def untouched(self):
        for name in ("imported", "provider", "opened", "home", "calls", "reads"):
            self.assertFalse((self.root / name).exists(), name)

    def test_page_control_needs_review_before_import(self):
        self.command.extend(["--page", "/", "--focus-node", "0", "--focus-action"])
        self.refuse("file.py", PAGE)
        self.assertIn("--project-review", self.refusal)
        self.untouched()

    def test_page_text_has_no_form_result(self):
        self.source.write_text(PAGE)
        (self.root / "members.py").write_text(MEMBERS)
        self.layout.write_text(STYLE)
        self.pin("--page", "/", "--focus-node", "0", "--focus-result")
        self.refuse("file.py", PAGE)
        self.assertIn("Choose a form", self.refusal)

    def test_guarded_field_targets_only_selected_key(self):
        source = (
            PAGE.replace(
                "import hug",
                "import hug\nfrom dataclasses import dataclass\n@dataclass\nclass Task:\n    note: str",
            )
            .replace("save(note: str", "save(task: Task")
            .replace(
                "hug.form(save), hug.table",
                'hug.form(save, key="first"), hug.row(hug.form(save, key="second")), hug.table',
            )
        )
        self.desk("0.1.0", "--focus-field", "task.note", source=source)
        self.start("file.py")
        self.assertEqual(self.send(OPEN), {"sign_in": "/desk"})
        self.assertEqual(
            self.send({"action": "sign_in", "authorization": "invalid"}),
            {"denied": True},
        )
        reply = self.send({"action": "sign_in", "authorization": "first"})
        first, row, table = reply["root"]["children"]
        self.assertNotIn("initial_path", first)
        self.assertNotIn("initial_path", table)
        chosen = row["children"][0]
        self.assertEqual(chosen["id"], "second")
        self.assertEqual(chosen["initial_field"], "task.note")
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.root / "reads").exists())

    def test_page_action(self):
        self.desk("0.0", "--focus-action")
        self.start("file.py")
        reply = self.send({"action": "sign_in", "authorization": "first"})
        self.assertTrue(reply["root"]["children"][0]["initial_action"])
        self.assertFalse(self.calls.exists())

    def test_page_result(self):
        self.desk("0.0", "--focus-result")
        self.start("file.py")
        reply = self.send({"action": "sign_in", "authorization": "first"})
        self.assertTrue(reply["root"]["children"][0]["initial_result"])
        self.assertFalse(self.calls.exists())

    def test_actor_is_never_focusable(self):
        self.desk("0.0", "--focus-field", "_actor")
        self.start("file.py")
        self.assertEqual(
            self.send({"action": "sign_in", "authorization": "first"}), {"denied": True}
        )
        self.assertFalse(self.calls.exists())

    def test_hidden_placement_refused_before_import(self):
        self.pin("--focus-block", "hidden")
        self.refuse("file.py", self.source.read_text())
        self.untouched()

    def test_curated_placement_refused_before_import(self):
        self.layout.write_text(
            DESIGN.replace('hidden = ["file.py:sum"]', "").replace(
                "version = 1", 'version = 1\nmembers = ["file.py:quote"]'
            )
        )
        self.pin("--focus-block", "hidden")
        self.refuse("file.py", self.source.read_text())
        self.untouched()

    def test_visible_nested_placement_admits_one_action(self):
        self.pin("--focus-block", "visible")
        self.start("file.py")
        children = self.send(OPEN)["root"]["children"]
        self.assertEqual(len(children), 1)
        self.assertTrue(children[0]["initial_target"])
        self.assertEqual(children[0]["control"]["id"], "quote")
        self.assertIn(
            "error",
            self.send(
                {"action": "submit", "id": "sum", "values": {"a": "12", "b": "8"}}
            ),
        )
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(picker["bridge"]["QUOTE"]), {"result": "45.0"})

    def test_reviewed_form_cannot_silently_become_a_page(self):
        self.pin()
        (self.root / "members.py").write_text(MEMBERS)
        self.refuse("file.py", PAGE)
        self.assertIn("changed", self.refusal)
        self.untouched()

    def test_appearance_change_invalidates_protected_review(self):
        self.desk()
        self.layout.write_text(STYLE.replace("spacing = 8", "spacing = 9"))
        self.refuse("file.py", PAGE)
        self.assertIn("changed", self.refusal)
        self.untouched()

    def test_imported_provider_change_invalidates_review(self):
        self.desk()
        (self.root / "members.py").write_text(MEMBERS.replace("Kim", "Lee"))
        self.refuse("file.py", PAGE)
        self.assertIn("changed", self.refusal)
        self.untouched()

    def test_reviewed_page_never_falls_back_to_an_automatic_module(self):
        self.desk()
        self.refuse("file.py", bridge["TOOLS"])
        self.assertIn("changed", self.refusal)
        self.untouched()

    def test_reviewed_public_route_cannot_start_protected_neighbor(self):
        self.source.write_text(PAGE)
        (self.root / "members.py").write_text(MEMBERS)
        self.layout.write_text(STYLE)
        self.pin("--page", "/")
        self.start("file.py")
        self.assertEqual(self.send(OPEN)["root"], {"kind": "text", "text": "Public"})
        self.assertFalse((self.root / "opened").exists())
        self.assertIn("error", self.send({"action": "read", "id": "recent"}))
        self.assertFalse((self.root / "reads").exists())

    def test_protected_scope_stays_bound_to_each_actor(self):
        self.desk()
        self.untouched()
        self.start("file.py")
        self.assertEqual(self.send(OPEN), {"sign_in": "/desk"})

        def sign_in(value):
            return self.send({"action": "sign_in", "authorization": value})

        self.assertEqual(sign_in("invalid"), {"denied": True})
        self.assertFalse((self.root / "opened").exists())
        first, second = sign_in("first"), sign_in("second")
        self.assertNotEqual(first["access"], second["access"])
        for reply in (first, second):
            root = reply["root"]
            self.assertTrue(root["children"][1]["initial_target"])
            self.assertEqual(root["appearance"][-1]["rules"]["shared"], {"spacing": 8})
        self.assertFalse((self.root / "home").exists())
        self.assertFalse((self.root / "reads").exists())

        def read(reply, **options):
            return self.send(
                {"action": "read", "id": "recent", "access": reply["access"], **options}
            )

        a = read(first)
        self.assertEqual(a["rows"], [["Kim"]])
        self.assertIn("error", read(second, page=a["next"]))
        self.assertIn(
            "error",
            self.send(
                {
                    "action": "submit",
                    "id": "save",
                    "access": first["access"],
                    "values": {"note": "hello", "_actor": "Jo"},
                }
            ),
        )
        self.assertFalse(self.calls.exists())
        (self.root / "Kim.revoked").touch()
        self.assertTrue(read(first)["denied"])
        self.assertEqual(read(second)["rows"], [["Jo"]])
        self.assertEqual((self.root / "reads").read_text().splitlines(), ["Kim", "Jo"])


if __name__ == "__main__":
    unittest.main()
