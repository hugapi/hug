"""Move a generated entry into a clean interpreter with only local wheels."""

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import test_generated_app
import test_web_command
from test_runtime import request

WHEEL = os.getenv("HUG_TRIAL_WHEEL")
PACKAGE = {
    "parcel_rates/__init__.py": 'from .cost import postage as estimate\n__all__ = ["estimate"]\n',
    "parcel_rates/cost.py": """
from pathlib import Path

def postage(weight):
    with Path("calls").open("a") as log:
        print(weight, file=log)
    return weight * 125
""",
}


def make_wheel(folder, version, package):
    # Pure Python keeps this offline without requiring a build backend.
    meta = f"parcel_rates-{version}.dist-info"
    wheel = folder / f"parcel_rates-{version}-py3-none-any.whl"
    contents = {
        **package,
        f"{meta}/METADATA": f"Metadata-Version: 2.1\nName: parcel-rates\nVersion: {version}\n",
        f"{meta}/WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    with ZipFile(wheel, "w") as archive:
        records = []
        for name, source in contents.items():
            data = source.encode()
            digest = (
                base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                .decode()
                .rstrip("=")
            )
            archive.writestr(name, data)
            records.append(f"{name},sha256={digest},{len(data)}\n")
        archive.writestr(f"{meta}/RECORD", "".join(records) + f"{meta}/RECORD,,\n")
    return wheel


@unittest.skipUnless(
    WHEEL and test_generated_app.GENERATOR, "Set HUG_TRIAL_WHEEL and HUG_AUTHOR_FIXTURE"
)
class LibraryRelocation(unittest.TestCase):
    def setUp(self):
        work = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="library move "))
        )
        with tempfile.TemporaryDirectory() as src:
            self.root = Path(src)
            (self.root / "parcel_rates").mkdir()
            for name, text in PACKAGE.items():
                (self.root / name).write_text(text, encoding="utf-8")
            entry = test_generated_app.GeneratedAppTests.propose(
                self, "library", json.dumps(PACKAGE)
            )["app.py"]
        self.assertNotIn(src, entry)
        self.root = work / "deployed app"
        self.root.mkdir()
        (self.root / "app.py").write_text(entry, encoding="utf-8")

        env = work / "clean"
        venv.EnvBuilder(with_pip=False).create(env)
        scripts = env / ("Scripts" if os.name == "nt" else "bin")
        self.python = scripts / ("python.exe" if os.name == "nt" else "python")
        self.hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.env = {"HUG_PYTHON": str(self.python), "PATH": str(scripts)}
        if os.name == "nt":
            self.env["SystemRoot"] = os.environ["SystemRoot"]
        self.enterContext(patch.object(test_web_command, "HUG", self.hug))
        self.install(Path(WHEEL).resolve())

    def install(self, wheel):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "--no-cache-dir",
                "--python",
                self.python,
                "install",
                "--no-index",
                "--no-deps",
                "--only-binary=:all:",
                wheel,
            ],
            check=True,
            cwd=self.root.parent,
            capture_output=True,
            timeout=60,
        )

    def check(self, code=None):
        result = subprocess.run(
            [self.hug, "check", "app.py", "--runtime", "--json"],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, int(code is not None), result)
        self.assertNotIn("private-canary", result.stdout + result.stderr)
        diagnostics = json.loads(result.stdout)["diagnostics"]
        self.assertEqual([d["code"] for d in diagnostics], [code] if code else [])
        if code:
            error = test_web_command.WebCommand.command(
                self, "web", "app.py", "--no-open"
            )
            self.assertNotIn("private-canary", error)
            self.assertEqual((self.root / "stdout").read_bytes(), b"")
            if code == "HUG-IMPORT-001":
                self.assertIn("HUG_PYTHON", error)

    def test_only_the_installed_dependency_can_supply_the_reviewed_action(self):
        calls = self.root / "calls"
        entry = (self.root / "app.py").read_bytes()
        self.check("HUG-IMPORT-001")
        matching = make_wheel(self.root.parent, "1.0", PACKAGE)
        self.install(matching)
        self.check()
        with test_web_command.WebCommand.launch(
            self, "web", "app.py", "--no-open"
        ) as host:
            cookie, fields, _ = test_generated_app.GeneratedAppTests.form(self, host)
            self.assertEqual(request(host, path="/estimate")[0], 404)
            self.assertFalse(calls.exists())
            self.assertEqual(
                request(host, fields | {"weight": "10"}, Cookie=cookie)[0], 303
            )
            self.assertIn("<pre>1250</pre>", request(host, Cookie=cookie)[2])
        self.assertEqual(calls.read_text().splitlines(), ["10"])
        changed = {k: s.replace("weight", "kilograms") for k, s in PACKAGE.items()}
        self.install(make_wheel(self.root.parent, "2.0", changed))
        self.check("HUG-LIBRARY-001")
        # The existing weight binding still matches, but the added control
        # would let a user change the price without an application edit.
        extra = PACKAGE | {
            "parcel_rates/cost.py": PACKAGE["parcel_rates/cost.py"]
            .replace("postage(weight)", "postage(weight, *, multiplier=2)")
            .replace("weight * 125", "weight * 125 * multiplier")
        }
        self.install(make_wheel(self.root.parent, "2.1", extra))
        self.check("HUG-LIBRARY-001")
        broken = PACKAGE | {
            "parcel_rates/cost.py": "raise ImportError('private-canary')"
        }
        self.install(make_wheel(self.root.parent, "3.0", broken))
        self.check("HUG-IMPORT-001")
        self.install(matching)
        self.check()
        self.assertEqual(calls.read_text().splitlines(), ["10"])
        self.assertEqual((self.root / "app.py").read_bytes(), entry)
