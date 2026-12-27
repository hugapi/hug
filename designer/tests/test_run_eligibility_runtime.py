"""Installed studio Run boundary. No app, provider or control may execute."""

import sys
import tempfile
import unittest
from pathlib import Path

from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, SCRIPTS, SUFFIX, protocol_args, source_argument

MARKER = """from pathlib import Path
Path(__file__).with_name("imported").touch()
"""
TOOLS = """def record(title: str):
    return title

def other(title: str):
    return title
"""
PROVIDER = """def identify(request) -> str:
    raise PermissionError
"""
PLACEMENT = """
@hug.page("/", provide={"_actor":identify})
def home(*, _actor):
    return hug.form(record, button="Record")
"""
PAGE = (
    "import hug\nfrom records import record\nfrom policy import identify\n" + PLACEMENT
)


class Eligibility(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.actions = self.root / "records.py"
        self.actions.write_text(MARKER + TOOLS, encoding="utf-8")
        self.policy = self.root / "policy.py"
        self.policy.write_text(MARKER + PROVIDER, encoding="utf-8")
        self.app = self.root / "app.py"
        self.app.write_text(MARKER + PAGE, encoding="utf-8")
        self.addCleanup(self.untouched)

    def untouched(self):
        self.assertFalse((self.root / "imported").exists())

    def session(self, path=None, function=None):
        args = (
            ["--project", str(self.root)]
            if path is None
            else ["--source", source_argument(path)]
        )
        if function:
            args += ["--function", function]
        return self.enterContext(
            Session(
                SCRIPTS / f"hug-studio{SUFFIX}",
                [*args, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )

    def select(self, editor, module, name):
        targets = editor.request("project")["targets"]
        matches = [
            i
            for i, t in enumerate(targets)
            if t["file"] == module and t["name"] == name
        ]
        self.assertEqual(len(matches), 1)
        target = matches[0]
        doc = editor.request("open", target=target)
        return {"target": target, "revision": doc["revision"]}

    def test_identity_and_provider_placement_are_checked_before_approval(self):
        (self.root / "other.py").write_text(MARKER + TOOLS, encoding="utf-8")
        editor = self.session()
        for path, name in (("records.py", "record"), ("policy.py", "identify")):
            choice = self.select(editor, path, name)
            for host in ("flutter_native", "flutter_web", "web", "native"):
                with (
                    self.subTest(module=path, surface=host),
                    self.assertRaisesRegex(StudioError, "guarded page"),
                ):
                    editor.request("runreview", **choice, surface=host)
        for module, name in (("other.py", "record"), ("records.py", "other")):
            choice = self.select(editor, module, name)
            self.assertIn(
                "approval", editor.request("runreview", **choice, surface="flutter_web")
            )
        page = self.select(editor, "app.py", "home")
        review = editor.request("runreview", **page, surface="flutter_web")
        self.assertTrue(review["sign_in"])
        self.assertEqual(review["route"], "/")

    def test_own_module_check_in_restricted_launch(self):
        # An invalid sibling is outside this launch's inventory.
        self.policy.write_text("not valid python", encoding="utf-8")
        self.app.write_text(
            MARKER + "import hug\n" + TOOLS + PROVIDER + PLACEMENT, encoding="utf-8"
        )
        for function in (None, "record"):
            editor = self.session(self.app, function)
            choice = self.select(editor, "app.py", "record")
            with self.assertRaisesRegex(StudioError, "guarded page"):
                editor.request("runreview", **choice, surface="flutter_web")

    def test_private_inputs_including_defaulted_actor_do_not_receive_approval(self):
        for parameter in ("_actor", "_actor: str = 'private-canary'", "_account=None"):
            with self.subTest(parameter=parameter):
                self.actions.write_text(
                    MARKER + f"def record(title:str, *, {parameter}): return title\n",
                    encoding="utf-8",
                )
                editor = self.session(self.actions, "record")
                choice = self.select(editor, "records.py", "record")
                with self.assertRaisesRegex(StudioError, "private inputs") as refused:
                    editor.request("runreview", **choice, surface="flutter_web")
                self.assertNotIn("private-canary", str(refused.exception))
                self.assertNotIn(
                    parameter.split(":")[0].split("=")[0], str(refused.exception)
                )

    def test_review_binds_project_settings_and_imported_policy(self):
        editor = self.session()
        choice = self.select(editor, "app.py", "home")
        for file in (
            self.root / "hug.layout.toml",
            self.policy,
            self.app.with_suffix(".hug.toml"),
        ):
            with self.subTest(file=file.name):
                before = file.read_bytes() if file.exists() else None
                review = editor.request("runreview", **choice, surface="flutter_web")
                self.assertTrue(review["sign_in"])
                file.write_bytes((before or b"") + b"# changed\n")
                with self.assertRaisesRegex(StudioError, "[Rr]eopen|[Rr]eview"):
                    editor.request(
                        "run", **choice, approval=review["approval"], trust=True
                    )
                if before is None:
                    file.unlink()
                else:
                    file.write_bytes(before)
                with self.assertRaises(StudioError):
                    editor.request(
                        "run", **choice, approval=review["approval"], trust=True
                    )
                self.assertFalse(editor.request("runstatus")["running"])

    def test_package_page_keeps_focus_and_rechecks_initializer(self):
        package = self.root / "desk"
        package.mkdir()
        init = package / "__init__.py"
        init.touch()
        path = package / "events.py"
        path.write_text(
            'import hug\n@hug.page("/details")\ndef details(): return hug.column(hug.heading("Details"))\n',
            encoding="utf-8",
        )
        editor = self.session()
        file = str(path.relative_to(self.root))
        choice = self.select(editor, file, "details")
        for host in ("flutter_native", "flutter_web"):
            review = editor.request(
                "runreview", **choice, surface=host, focus_node="0.0"
            )
            self.assertEqual(review["file"], file)
            self.assertEqual(review["route"], "/details")
            self.assertEqual(review["focus_node"], "0.0")
        init.write_text(MARKER, encoding="utf-8")
        with self.assertRaisesRegex(StudioError, "[Rr]eopen|[Rr]eview"):
            editor.request("run", **choice, approval=review["approval"], trust=True)
        self.assertFalse((package / "imported").exists())
        self.assertFalse(editor.request("runstatus")["running"])

    def test_new_guard_between_review_and_launch_consumes_approval(self):
        self.app.write_text(MARKER, encoding="utf-8")
        editor = self.session()
        choice = self.select(editor, "records.py", "record")
        review = editor.request("runreview", **choice, surface="flutter_web")
        self.app.write_text(MARKER + PAGE, encoding="utf-8")
        with self.assertRaisesRegex(StudioError, "guarded page"):
            editor.request("run", **choice, approval=review["approval"], trust=True)
        self.app.write_text(MARKER, encoding="utf-8")
        with self.assertRaises(StudioError):
            editor.request("run", **choice, approval=review["approval"], trust=True)
        self.assertFalse(editor.request("runstatus")["running"])


if __name__ == "__main__":
    unittest.main()
