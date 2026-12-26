"""Resolve the docs executable from the imported wheel, independently of PATH."""

import os
import shutil
import sysconfig
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from hug import docs

EXE = "hug.exe" if os.name == "nt" else "hug"


class DocsSDK(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        project = self.root / "Project"
        project.mkdir()
        (project / "README.md").write_text("# Field notes\n")
        self.enterContext(chdir(project))
        self.enterContext(patch.dict(os.environ, PATH=str(project)))
        self.installed = Path(sysconfig.get_path("scripts")) / EXE

        self.enterContext(
            patch.dict(sysconfig.get_config_vars(), userbase=str(self.root))
        )
        user = sysconfig.get_paths(sysconfig.get_preferred_scheme("user"))
        self.user = Path(user["platlib"])
        self.user_scripts = Path(user["scripts"])
        self.assertTrue(self.user_scripts.is_relative_to(self.root))
        self.target = self.root / "custom install"

    def test_user_and_target_exports_match_the_environment_install(self):
        reference = docs.build(output="reference")
        for name, site, scripts in (
            ("user", self.user, self.user_scripts),
            (
                "target",
                self.target,
                self.target / ("Scripts" if os.name == "nt" else "bin"),
            ),
        ):
            with self.subTest(name=name):
                scripts.mkdir(parents=True)
                shutil.copy(self.installed, scripts / EXE)
                with (
                    patch.object(docs, "__file__", str(site / "hug" / "docs.py")),
                    patch.object(
                        docs.subprocess, "run", wraps=docs.subprocess.run
                    ) as run,
                ):
                    output = docs.build(output=name)
                self.assertEqual(run.call_args.args[0][0], scripts / EXE)
                for file in ("index.html", "_hug/index.json"):
                    self.assertEqual(
                        (output / file).read_bytes(), (reference / file).read_bytes()
                    )

    def test_missing_executable_never_uses_environment_or_working_directory(self):
        shutil.copy(self.installed, EXE)
        for site in (self.target, self.user):
            with (
                self.subTest(site=site),
                patch.object(docs, "__file__", str(site / "hug" / "docs.py")),
                patch.object(docs.subprocess, "run") as run,
                self.assertRaisesRegex(FileNotFoundError, "Reinstall the Hug wheel"),
            ):
                docs.build(output="site")
            run.assert_not_called()
            self.assertFalse(Path("site").exists())
