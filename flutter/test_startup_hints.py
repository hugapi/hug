"""Run with the paired core and Flutter wheels via python -IB flutter/test_startup_hints.py."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug.docs import _executable

SOURCE = """from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

with Path("imported").open("a") as log:
    print("import", file=log)

Member = Literal["private-canary", "fictional"]

@dataclass
class Entry:
    author: Member
    added: datetime

_entries: list[Entry] = []

def create(item: Entry):
    Path("called").touch()
    _entries.append(item)

def entries() -> list[Entry]:
    return _entries
"""


class StartupHints(unittest.TestCase):
    def test_named_form_refusals_before_import(self):
        source = """from pathlib import Path
import hug
Path("imported").touch()

def _identity(fn):
    return fn

@hug.example(weight=10).named("private-canary")
def quote(weight: float):
    Path("called").touch()
    return weight
"""
        bare = source.replace("weight: float", "weight")
        for program, stub, correction in [
            (
                source.replace("def quote", "@_identity\ndef quote"),
                "",
                "undecorated public wrapper",
            ),
            (
                source.replace("def quote", "@_identity\ndef quote")
                + "\ndef other(value: float): return value\n",
                "def other(private_canary: float): ...",
                "undecorated public wrapper",
            ),
            (bare, "def quote(mass: float): ...", "Match parameter names"),
            (
                source.replace("weight: float", "*weight").replace(
                    '@hug.example(weight=10).named("private-canary")', ""
                ),
                "",
                "No interactive form for quote",
            ),
            (
                bare,
                "@_identity\ndef quote(weight: float): ...",
                "journal.pyi for decorators",
            ),
            (
                source.replace("weight=10", 'weight=int("private-canary")'),
                "",
                "Example at line 8: Use a short literal",
            ),
        ]:
            for command in (["ui"], ["web", "--no-open"]):
                with (
                    self.subTest(command=command, correction=correction),
                    tempfile.TemporaryDirectory() as folder,
                ):
                    root = Path(folder)
                    (root / "journal.py").write_text(program, encoding="utf-8")
                    if stub:
                        (root / "journal.pyi").write_text(stub, encoding="utf-8")
                    run = self.launch(root, command, "quote")
                    self.assertFalse((root / "imported").exists())
                    self.assertFalse((root / "called").exists())
                    self.assertEqual(run.returncode, 2, run.stderr)
                    self.assertEqual(run.stdout, "")
                    self.assertIn(correction, run.stderr)
                    self.assertIn("hug inspect journal.py:quote --types", run.stderr)
                    self.assertNotIn("private-canary", run.stderr)
                    self.assertNotIn("_identity", run.stderr)

    def launch(self, root, command, target):
        return subprocess.run(
            [_executable(), *command, target],
            cwd=root,
            env=dict(
                os.environ,
                HUG_PYTHON=sys.executable,
                DISPLAY=":missing",
                WAYLAND_DISPLAY="missing",
            ),
            timeout=8,
            capture_output=True,
            text=True,
            check=False,
        )

    def failure(self, target, source, *, native=False, seed=None):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "journal.py").write_text(source, encoding="utf-8")
            if seed:
                seed(root)
                before = (root / "private-canary.sqlite3").read_bytes()
            command = ["ui"] if native else ["web", "--no-open"]
            run = self.launch(root, command, target)
            if seed:
                self.assertEqual(before, (root / "private-canary.sqlite3").read_bytes())
            self.assertFalse((root / "called").exists())
            loaded = root / "imported"
            if loaded.exists():
                self.assertEqual(loaded.read_text().splitlines(), ["import"])
            self.assertEqual(run.stdout, "")
            self.assertNotEqual(run.returncode, 0)
            self.assertNotIn("private-canary", run.stderr)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr

    def test_local_module_and_named_diagnostics(self):
        for old, new, name, line, code, correction in [
            ("Member =", "Member:", "create", 9, "001", "Use ="),
            (
                "-> list[Entry]",
                "-> list[Entries]",
                "entries",
                22,
                "002",
                "list[Record]",
            ),
            (
                "added: datetime",
                "added: datetime.now",
                "entries",
                14,
                "003",
                "default_factory=datetime.now",
            ),
            (
                "author: Member",
                "author: Misspelled",
                "create",
                13,
                "004",
                "define or import",
            ),
        ]:
            for target in (".", name, "journal.py:" + name):
                with self.subTest(target=target, code=code):
                    error = self.failure(target, SOURCE.replace(old, new))
                    self.assertIn(f"journal.py:{line} [HUG-RECORD-{code}]", error)
                    self.assertIn(correction, error)

    def test_unrelated_failure_has_no_record_advice(self):
        error = self.failure(
            "create", SOURCE + 'raise RuntimeError("private-canary")\n'
        )
        self.assertIn("Could not import journal.py", error)
        self.assertNotIn("HUG-RECORD", error)

    def test_clock_defaults_and_choices(self):
        source = SOURCE.replace("import dataclass", "import dataclass, field")
        source = source.split("def entries")[0]
        for old, new, line, code, advice in [
            (
                "added: datetime",
                "added: datetime = field(default_factory=datetime.now)",
                14,
                "005",
                "init=False",
            ),
            (
                "added: datetime",
                "added: datetime = field(init=False, default_factory=datetime.now())",
                14,
                "005",
                "lambda",
            ),
            ("added: datetime", "added: datetime = datetime.now", 14, "005", "factory"),
            (
                "added: datetime",
                "minutes: int = 'private-canary'",
                14,
                "006",
                "matching value",
            ),
            ('"fictional"', "1", 9, "007", "string Literal"),
        ]:
            for target in (".", "create"):
                for native in (True, False):
                    with self.subTest(target=target, native=native, declaration=new):
                        error = self.failure(
                            target, source.replace(old, new), native=native
                        )
                        self.assertIn(f"journal.py:{line} [HUG-RECORD-{code}]", error)
                        self.assertIn(advice, error)

    def test_generated_factory_never_called_during_compilation(self):
        import inspect
        from dataclasses import dataclass, field

        from hug import _worker

        @dataclass
        class Item:
            title: str
            stamp: str = field(init=False, default_factory=lambda: self.fail("called"))
            bad: str = field(init=False, default_factory="private-canary")

        def save(item: Item):
            self.fail("called")

        with self.assertRaisesRegex(ValueError, "default_factory requires a callable"):
            list(_worker._fields(inspect.signature(save), {}, {}, []))

    def test_skipped_form_has_source_advice_before_import(self):
        source = SOURCE.replace("added: datetime", "added: datetime = datetime.now")
        # Abort explicitly at import, before the remaining form can open.
        source += 'raise RuntimeError("private-canary")\n'
        error = self.failure(".", source)
        self.assertIn("Some forms were skipped", error.split("running trusted")[0])
        self.assertIn("HUG-RECORD-005", error.split("running trusted")[0])

    def test_stale_database(self):
        from dataclasses import dataclass

        import hug

        @dataclass
        class Old:
            name: str

        def seed(root):
            db = hug.store.sqlite(root / "private-canary.sqlite3")
            db.collection("journal", Old).add(Old("private-canary"))

        source = (
            SOURCE
            + """import hug
db=hug.store.sqlite("private-canary.sqlite3")
db.collection("journal", Entry).count()
"""
        )
        for target in (".", "create"):
            for native in (True, False):
                error = self.failure(target, source, seed=seed, native=native)
                self.assertIn(f"at line {len(source.splitlines())}", error)
                self.assertIn("schema changed", error)
                self.assertIn("plan_migration()", error)

    def test_database_messages_require_a_framework_origin(self):
        source = SOURCE + "import hug\nraise ValueError(hug.store._SCHEMA_ERROR)\n"
        error = self.failure("create", source)
        self.assertIn("Check imports", error)
        self.assertNotIn("schema changed", error)

    def test_invalid_row_correction(self):
        source = """from pathlib import Path
import hug

def correct(entry:int,revision:int,minutes:int):
    Path("called").touch()

def recent(cursor=None,limit=5):
    Path("called").touch()

@hug.page("/")
def page():
    edit=hug.form(correct)
    mapping=edit.from_row(identity="entry",revision="revision",fields={"minutes":"minutes"})
    return hug.column(edit,hug.table(recent,columns=["entry","revision","title"], edit=mapping))
"""
        for native in (True, False):
            error = self.failure(".", source, native=native)
            self.assertIn("at line 14", error)
            self.assertIn("displayed table columns", error)
            error = self.failure(
                "journal.py", source.replace('{"minutes":', '{"title":'), native=native
            )
            self.assertIn("at line 13", error)
            self.assertIn("Map every public input", error)


if __name__ == "__main__":
    unittest.main()
