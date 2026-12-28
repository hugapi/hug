"""Keep the reviewed index and its canonical proposal files in agreement."""

import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path

INDEX = Path(__file__).resolve().parents[1] / "tools/hope_index.py"


@unittest.skipUnless(INDEX.is_file(), "checkout only")
class ProposalIndex(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.inventory = runpy.run_path(str(INDEX))["inventory"]
        self.git("init", "-q")
        self.folder = self.root / "all"
        self.folder.mkdir()
        self.index = self.folder / "HOPE-0--Index.md"
        self.entry = "| 0 | [Index](HOPE-0--Index.md) | Informational | Accepted |\n"
        self.header = "| HOPE: | 0 |\n| Title: | Index |\n| Status: | Accepted |\n| Type: | Informational |\n"
        self.index.write_text(self.header + self.entry)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "fixture",
        )
        return self.git("rev-parse", "HEAD")

    def test_drafts_are_distinct_and_links_not_counted(self):
        drafts = self.root / "drafts"
        drafts.mkdir()
        for name in ["First", "Second"]:
            file = self.folder / f"HOPE-9999--{name}.md"
            file.write_text(
                self.header.replace("0", "9999")
                .replace("Index", name)
                .replace("Accepted", "Draft")
            )
            (drafts / file.name).symlink_to("../all/" + file.name)
        rev = self.commit()
        result = self.inventory(self.root, [rev])
        self.assertEqual(set(result), {"0", "first", "second"})
        file.write_text(file.read_text() + "\n## Revised\n")
        with self.assertRaisesRegex(ValueError, "competing"):
            self.inventory(self.root, [rev, self.commit()])

    def test_index_status_and_duplicate_decisions_are_checked(self):
        for entry in [
            self.entry.replace("Accepted", "Draft"),
            self.entry * 2,
            self.entry.replace("Index.md", "Other.md"),
        ]:
            self.index.write_text(self.header + entry)
            with self.assertRaises(ValueError):
                self.inventory(self.root, [self.commit()])
