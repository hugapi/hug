"""Exercise keyboard authoring in a disposable project with the installed CLI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

SOURCE = """from pathlib import Path
import hug

Path("imported").touch()
print("CANARY import")

@hug.example(weight=3).named("Three").returns(6)
def quote(weight: int, *, rush: bool = False):
    with Path("calls").open("a") as log:
        print(weight, rush, file=log)
    print("CANARY handler")
    return weight * 2 + rush
"""
DRAFT = "Two\n2\n\n4\n"
SAVE = "\nAPPROVE\nSAVE\n"


class SaveExample(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "parcel.py"
        self.source.write_text(
            SOURCE.replace('Path("imported")', f"Path({str(self.root / 'imported')!r})")
        )
        self.path = self.root / "parcel.quote.examples.json"

    def invoke(self, *args, keys="", status=0):
        result = subprocess.run(
            args,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            input=keys,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        report = result.stdout + result.stderr
        self.assertNotIn("CANARY", report)
        self.assertEqual(result.returncode, status, report)
        return report

    def author(self, keys, status=0, target="quote"):
        return self.invoke(
            sys.executable,
            "-IB",
            "-m",
            "hug._save_example",
            target,
            keys=keys,
            status=status,
        )

    def test_skip_is_inert_and_saved_assertion_replays(self):
        report = self.author(DRAFT + SAVE)
        self.assertIn(repr(self.path.read_bytes()), report)
        self.assertIn("Two", self.invoke(HUG, "inspect", "quote", "--examples"))
        self.assertFalse((self.root / "imported").exists())
        self.assertIn("PASS", self.invoke(HUG, "test", "quote", "--example", "Two"))
        self.assertEqual((self.root / "calls").read_text(), "2 False\n")

    def test_observation_never_replaces_expectation(self):
        log = self.root / "count"
        self.source.write_text(SOURCE.replace('Path("calls")', f"Path({str(log)!r})"))
        report = self.author(
            "Rush\n2\ntrue\n4\nRUN\nAPPROVE\nSAVE\n", target="parcel.py:quote"
        )
        self.assertIn("FAIL Observed", report)
        self.assertIn('"value": 5', report)
        self.assertEqual(log.read_text(), "2 True\n")
        self.assertEqual(
            json.loads(self.path.read_bytes())["cases"][0]["expectation"]["value"], 4
        )
        self.invoke(HUG, "test", "quote", "--example", "Rush", status=1)

    def test_extension_selection_during_run_and_before_save(self):
        project = self.root / "pyproject.toml"
        self.source.write_text(f"""import tomllib
from pathlib import Path

def quote(n: int):
    config = tomllib.loads(Path("pyproject.toml").read_text())
    assert config == {{"tool":{{"hug":{{"extensions":{{"enabled":[],"disabled":["local-demo"]}}}}}}}}
    Path({str(project)!r}).unlink()
    return n
""")
        for keys in ("Sample\n2\n2\n", "SUITE Sample\n2\n2\n\n"):
            with self.subTest(keys=keys):
                project.write_text(
                    'private="CANARY"\n[tool.hug.extensions]\ndisabled=["Local_Demo"]'
                )
                report = self.author(keys + "RUN" + SAVE, 2)
                self.assertIn("PASS Observed", report)
                self.assertIn("changed", report)
                self.assertFalse(self.path.exists())
                self.assertFalse((self.root / "parcel.quote.hug.json").exists())
        project.write_text('[tool.hug.extensions]\nenabled="CANARY"')
        self.assertIn("pyproject.toml", self.author("", 2))

    def test_failed_import_blocks_save(self):
        self.source.write_text('raise RuntimeError("CANARY")\n' + SOURCE)
        report = self.author(DRAFT + "RUN" + SAVE, 2)
        self.assertIn("Cannot verify", report)
        self.assertFalse(self.path.exists())

    def test_unexpected_text_is_withheld_and_approval_can_be_declined(self):
        self.source.write_text(
            SOURCE.replace("return weight * 2 + rush", 'return "CANARY"')
        )
        report = self.author(DRAFT + "RUN\nno\nSAVE\n", 1)
        self.assertIn("withheld", report)
        self.assertFalse(self.path.exists())

    def test_preserves_existing_bytes_without_disclosing_cases(self):
        old = b'{"cases":[{"id":"prior","name":"CANARY","inputs":{"weight":7},"expectation":{"kind":"returns","value":14}}], "version":1}\r\n'
        self.path.write_bytes(old)
        offset = old.rindex(b"]")
        report = self.author(DRAFT + SAVE)
        new = self.path.read_bytes()
        self.assertTrue(new.startswith(old[:offset]))
        self.assertTrue(new.endswith(old[offset:]))
        self.assertIn(
            f"offset {offset} " + repr(new[offset : len(new) - len(old) + offset]),
            report,
        )
        self.assertIn("PASS", self.invoke(HUG, "test", "quote", "--example", "prior"))

    def test_cancel_at_each_decision(self):
        for keys in ("", "no\n", "\n", "\nno\nSAVE\n", "\nAPPROVE\nno\n"):
            with self.subTest(keys=keys):
                self.author(DRAFT + keys, 1)
                self.assertFalse(self.path.exists())
                self.assertFalse((self.root / "imported").exists())

    def test_refuse_ineligible_before_prompting(self):
        for declaration in ("password: str", "_actor: str", "key: int", "path: bytes"):
            self.source.write_text(
                f'raise RuntimeError("CANARY")\ndef quote({declaration}): pass\n'
            )
            self.assertNotIn("Example name", self.author("", 2))
        for prefix in ("@hug.ui('/edit')\n", "__all__ = []\n"):
            self.source.write_text(f"import hug\n{prefix}def quote(n: int): pass\n")
            self.assertNotIn("Example name", self.author("", 2, "parcel.py:quote"))

    def test_invalid_or_conflicting_data_cannot_run(self):
        for draft in (
            "Three\n",
            "Other\n3\n\n6\n",
            'Text\n"CANARY"\n\n0\n',
            "Bad\nNaN\n",
            'Bad\n4\n\n"Bearer CANARY"\n',
        ):
            with self.subTest(draft=draft):
                self.assertNotIn("Trust this", self.author(draft + "RUN" + SAVE, 2))
                self.assertFalse(self.path.exists())
        self.path.write_text('{"version":1,"cases":[],"cases":["CANARY"]}')
        self.author(DRAFT + SAVE, 2)
        self.assertIn("CANARY", self.path.read_text())

    @unittest.skipUnless(os.name == "posix", "symlink creation")
    def test_refuse_companion_symlink(self):
        before = self.source.read_bytes()
        self.path.symlink_to(self.source)
        self.author(DRAFT + SAVE, 2)
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(self.source.read_bytes(), before)

    def test_stale_source_or_companion_blocks_save(self):
        for path in (self.source, self.path):
            with self.subTest(path=path):
                self.source.write_text(
                    SOURCE + f"Path({str(path)!r}).write_text('CANARY')\n"
                )
                self.assertIn("changed", self.author(DRAFT + "RUN" + SAVE, 2))
                self.assertEqual(path.read_text(), "CANARY")
                if path == self.source:
                    self.assertFalse(self.path.exists())

    def test_stubbed_run_cannot_report_a_false_adapter_pass(self):
        self.source.with_suffix(".pyi").write_text(
            "def quote(weight: int, *, rush: bool = ...) -> float: ...\n"
        )
        report = self.author(DRAFT + "RUN" + SAVE, 2)
        self.assertIn("Direct Python replay cannot verify the stub", report)
        self.assertNotIn("PASS", report)
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse(self.path.exists())
        self.author(DRAFT + SAVE)
        self.assertTrue(self.path.exists())
        self.assertFalse(self.source.with_suffix(".quote.hug.json").exists())
        self.assertFalse((self.root / "imported").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX modes")
    def test_keep_companion_permissions(self):
        self.path.write_text('{"version":1,"cases":[]}')
        self.path.chmod(0o640)
        self.author(DRAFT + SAVE)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
