"""Check picker launch authority without importing or starting an application."""

import sys
import tempfile
import unittest
from pathlib import Path

from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, SCRIPTS, SUFFIX, protocol_args, source_argument

SENTINEL = """from pathlib import Path
Path(__file__).with_name("imported").touch()
def double(number:int):
    return 2*number
"""


class Picker(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.pkg = self.root / "pkg"
        self.pkg.mkdir()
        self.source = self.pkg / "tools.py"
        for file in (self.source, self.pkg / "__init__.py", self.root / "main.py"):
            file.write_text(SENTINEL, encoding="utf-8")
        self.addCleanup(lambda: self.assertFalse(list(self.root.rglob("imported"))))

    def open(self, file=None):
        args = (
            ["--source", source_argument(file)]
            if file
            else ["--project", str(self.root)]
        )
        return self.enterContext(
            Session(
                SCRIPTS / f"hug-studio{SUFFIX}",
                [*args, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )

    def review(self, session, package="pkg", surface="flutter_web"):
        return session.request(
            "project_browser_review", package=package, surface=surface
        )

    def deny(self, session, receipt, package="pkg", trust=True):
        with self.assertRaises(StudioError):
            session.request(
                "project_browser_start",
                package=package,
                approval=receipt["approval"],
                trust=trust,
            )
        self.assertFalse(session.request("runstatus")["running"])

    def test_scope_surface_and_single_use(self):
        file = self.open(self.source)
        self.assertFalse(file.request("project").get("project_browser"))
        with self.assertRaises(StudioError):
            self.review(file)
        project = self.open()
        self.assertTrue(project.request("project")["project_browser"])
        for module in ("../pkg", "pkg.tools", "pkg.missing", "--help"):
            with self.assertRaises(StudioError):
                self.review(project, module)
        for kind in ("dev", "web", "native"):
            with self.assertRaises(StudioError):
                self.review(project, surface=kind)
        receipt = self.review(project)
        self.assertEqual(receipt["package"], "pkg")
        self.assertNotIn(str(self.root), str(receipt))
        self.deny(project, receipt, trust=False)
        self.deny(project, receipt)
        self.deny(project, self.review(project, package=""))
        self.deny(project, self.review(project), package="")
        old = self.review(project)
        (self.pkg / "another.py").write_text(SENTINEL, encoding="utf-8")
        self.deny(project, old)
        prior = self.review(project)
        project.request("rescan")
        self.deny(project, prior)

    def test_deferred_browse_only(self):
        for i in range(257):
            (self.root / f"tool{i}.py").write_text(SENTINEL, encoding="utf-8")
        project = self.open()
        tree = project.request("project_tree", module="pkg")
        self.assertTrue(tree["deferred"])
        self.assertTrue(tree["project_browser"])
        self.deny(project, self.review(project), trust=False)
        marker = self.root / (".guibuilder-" + "a" * 32 + ".recovery")
        marker.mkdir()
        with self.assertRaises(StudioError):
            self.review(project)
        self.assertFalse(project.request("runstatus")["running"])


if __name__ == "__main__":
    unittest.main()
