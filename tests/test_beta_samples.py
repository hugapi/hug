"""First-launch beta projects are personal copies, never an update target."""

import runpy
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tools/beta/samples.py"
FILES = {
    "shipping/file.py",
    "shipping/file.calculate_shipping.hug.json",
    "board/board.py",
    "board/board.home.hug.json",
    "quotes/README.md",
    "quotes/file.py",
    "quotes/file.quote_shipping.hug.json",
    "library/books.py",
    "library/README.md",
    "express/file.py",
}


class BetaSamples(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.seed = runpy.run_path(str(DRIVER))["seed"]
        self.home = self.root / "Home with spaces"
        self.projects = self.home / "projects"
        self.source = self.root / "examples"
        for name in FILES:
            destination = self.source / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / "examples" / name, destination)

    def test_only_approved_files_and_an_empty_blank_project(self):
        for name in ("board/board.sqlite3", "shipping/.env", "quotes/other.py"):
            (self.source / name).write_text("private")
        self.seed(self.home, self.source)
        self.assertEqual(
            {
                p.relative_to(self.projects).as_posix()
                for p in self.projects.rglob("*")
                if p.is_file()
            },
            FILES,
        )
        self.assertEqual(list((self.projects / "blank").iterdir()), [])
        for name in FILES:
            actual = self.projects / name
            self.assertEqual(actual.read_bytes(), (self.source / name).read_bytes())
            self.assertFalse(actual.samefile(self.source / name))

    def test_relaunch_preserves_changes_and_deletions_without_reading_samples(self):
        self.seed(self.home, self.source)
        edited = self.projects / "shipping/file.py"
        edited.write_text("my changes")
        deleted = self.projects / "board/board.py"
        deleted.unlink()
        (self.projects / "blank").rmdir()
        self.seed(self.home, self.root / "absent")
        self.assertEqual(edited.read_text(), "my changes")
        self.assertFalse(deleted.exists())
        self.assertFalse((self.projects / "blank").exists())

    def test_even_an_empty_existing_projects_directory_is_user_owned(self):
        self.projects.mkdir(parents=True)
        self.seed(self.home, self.source)
        self.assertEqual(list(self.projects.iterdir()), [])

    def test_missing_source_does_not_leave_a_partial_seed(self):
        (self.source / "express/file.py").unlink()
        with self.assertRaises(FileNotFoundError):
            self.seed(self.home, self.source)
        self.assertFalse(self.projects.exists())

    def link(self, path, target, directory=True):
        try:
            path.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Cannot create test symlinks: {error}")

    def test_refuses_source_links(self):
        alias = self.root / "alias"
        self.link(alias, self.source)
        with self.assertRaises(ValueError):
            self.seed(self.home, alias)
        file = self.source / "board/board.py"
        file.unlink()
        self.link(file, self.source / "shipping/file.py", False)
        with self.assertRaises(ValueError):
            self.seed(self.home, self.source)
        self.assertFalse(self.projects.exists())

    def test_refuses_home_and_projects_links_even_if_dangling(self):
        destination = self.root / "personal"
        destination.mkdir()
        alias = self.root / "alias"
        self.link(alias, destination)
        with self.assertRaises(ValueError):
            self.seed(alias / "nested", self.source)
        self.assertEqual(list(destination.iterdir()), [])
        self.home.mkdir()
        self.link(self.projects, destination / "missing")
        with self.assertRaises(ValueError):
            self.seed(self.home, self.source)
        self.assertEqual(list(destination.iterdir()), [])
