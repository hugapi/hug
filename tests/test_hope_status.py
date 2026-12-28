"""Exercise the conformance command against a disposable, deliberately broken app."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/hope_status.py"
SOURCE = """import pathlib
import unittest

class Case(unittest.TestCase):
    def test_double(self):
        scope = {}
        exec(pathlib.Path("double.py").read_text(),scope)
        self.assertEqual(scope["double"](2),4)

    def test_unrelated(self):
        pass
"""


@unittest.skipUnless(SCRIPT.exists(), "checkout tests only")
class Evidence(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.root / "tools/hope"
        self.data.mkdir(parents=True)
        shutil.copy(SCRIPT, self.data.parent)
        (self.root / "tests").mkdir()
        self.impl = self.root / "double.py"
        self.test = self.root / "tests/test_double.py"
        self.impl.write_text("def double(x): return x*2")
        self.test.write_text(SOURCE)
        inv = json.loads((SCRIPT.parent / "hope/inventory.json").read_text())
        self.proposal = inv["328"]
        self.row = {
            "id": "328-double",
            "hope": "328",
            "section": self.proposal["sections"][0],
            "description": "Double <script>",
            "area": "Fixture",
            "suite": "checkout",
            "source": ["double.py"],
            "tests": ["tests/test_double.py::Case.test_double"],
            "gap": "",
        }
        self.save()
        for cmd in (
            ["init", "-q"],
            ["add", "."],
            [
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-qm",
                "fixture",
            ],
        ):
            subprocess.run(["git", *cmd], cwd=self.root, check=True)

    def save(self):
        (self.data / "inventory.json").write_text(json.dumps({"328": self.proposal}))
        (self.data / "requirements.json").write_text(json.dumps([self.row]))

    def check(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-I", "tools/hope_status.py", "--json", *args],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            env=dict(
                os.environ, PATH="" if "--verify" not in args else os.environ["PATH"]
            ),
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def state(self, *args, **kwargs):
        return self.check(*args, **kwargs)["requirements"][0]["state"]

    def test_failure_skip_missing_and_restoration(self):
        self.assertEqual(self.state(), "Missing evidence")
        report = self.check("--verify")
        self.assertEqual(report["summary"], {"Verified": 1})
        (self.root / "baseline").write_text(json.dumps(report))
        self.impl.write_text("def double(x): return x+1")
        self.assertEqual(
            self.state("--changed", "--baseline", "baseline", code=1), "Stale evidence"
        )
        failure = self.check("--verify", code=1)["requirements"][0]
        self.assertEqual(failure["state"], "Failed")
        self.assertEqual(
            failure["receipt"]["last_pass"]["revision"],
            report["requirements"][0]["receipt"]["revision"],
        )
        self.impl.write_text("def double(x): return x*2")
        self.test.write_text(
            SOURCE.replace(
                "def test_double", "@unittest.skip('fixture')\n    def test_double"
            )
        )
        self.assertEqual(self.state("--verify", code=1), "Skipped")
        self.test.write_text(SOURCE.replace("test_double", "test_other"))
        self.assertEqual(self.state("--verify", code=1), "Missing test")
        self.test.write_text(SOURCE)
        self.assertEqual(self.state("--verify"), "Verified")
        self.assertFalse(self.check("--unverified")["requirements"])

    def test_proposal_and_environment(self):
        self.assertEqual(self.state("--verify"), "Verified")
        self.proposal["sha256"] = "a" * 64
        self.save()
        self.assertEqual(self.state(), "Stale evidence")
        self.assertEqual(
            self.state("--verify", "--proposals", ".", code=1), "Stale evidence"
        )
        self.row.update(suite="flutter", tests=["flutter/test/fixture.dart::double"])
        self.save()
        file = self.root / "flutter/test/fixture.dart"
        file.parent.mkdir(parents=True)
        file.write_text("test('double', () {});")
        self.assertEqual(self.state("--verify", code=1), "Environment unavailable")

    def test_receipt_consistency_and_nonexecuting_report(self):
        self.check("--verify")
        file = self.root / "target/hope/receipts/328-double.json"
        receipt = json.loads(file.read_text())
        receipt["results"][0]["state"] = "Skipped"
        file.write_text(json.dumps(receipt))
        self.assertEqual(self.state(code=1), "Contradictory evidence")
        self.test.write_text("open('executed','w').close()\n" + SOURCE)
        self.assertEqual(self.check("--html"), self.check())
        self.assertFalse((self.root / "executed").exists())
        self.assertIn(
            "Double &lt;script&gt;", (self.root / "target/hope/index.html").read_text()
        )

    def test_bad_reference(self):
        self.row["section"] = "not a heading"
        self.save()
        self.assertEqual(self.state(code=1), "Invalid reference")

    def test_manual_evidence_requires_retained_observation(self):
        import hashlib

        self.row.update(suite="manual", tests=[], state="Manual verification required")
        self.save()
        self.assertEqual(self.state("--verify"), "Manual verification required")
        template = self.check("--manual-template", "328-double")
        folder = self.root / "target/hope/receipts"
        folder.mkdir(parents=True)
        record = folder / "328-double.json"
        template.update(
            state="Verified",
            revision="d" * 40,
            observed="2026-12-28T14:20:00+00:00",
            platform="test",
            artifact={"build": "fixture"},
        )
        record.write_text(json.dumps(template))
        self.assertEqual(self.state(code=1), "Contradictory evidence")
        template["manual"].update(
            observer="Tester",
            steps="Double two",
            actual="4",
            file="proof",
            sha256=hashlib.sha256(b"4").hexdigest(),
        )
        record.write_text(json.dumps(template))
        self.assertEqual(self.state(), "Missing evidence")
        (folder / "proof").write_bytes(b"4")
        self.assertEqual(self.state(), "Verified")
        (folder / "proof").write_bytes(b"5")
        self.assertEqual(self.state(), "Stale evidence")

    def test_removed_baseline_check_is_visible(self):
        report = self.check("--verify")
        (self.root / "before.json").write_text(json.dumps(report))
        (self.data / "requirements.json").write_text("[]")
        self.assertEqual(
            self.check("--baseline", "before.json", code=1)["removed"], ["328-double"]
        )

    def test_exact_wheel_compares_installed_code_and_launcher(self):
        import hashlib
        import runpy
        from zipfile import ZipFile

        identify = runpy.run_path(str(SCRIPT))["wheel_identity"]
        wheel = self.root / "candidate.whl"
        cli = self.root / "hug"
        cli.write_bytes(b"launcher")
        files = {"hug/__init__.py": hashlib.sha256(b"code").hexdigest()}
        with ZipFile(wheel, "w") as output:
            output.writestr("hug/__init__.py", b"code")
            output.writestr("hug-1.data/scripts/hug", b"launcher")
        self.assertEqual(
            identify(wheel, files, cli), hashlib.sha256(wheel.read_bytes()).hexdigest()
        )
        with self.assertRaises(OSError):
            identify(wheel, {"hug/__init__.py": "different"}, cli)
        cli.write_bytes(b"other")
        with self.assertRaises(OSError):
            identify(wheel, files, cli)

    def test_changed_test_does_not_retain_its_receipt(self):
        self.assertEqual(self.state("--verify"), "Verified")
        self.test.write_text(SOURCE.replace("(2),4", "(2),5"))
        self.assertEqual(self.state("--requirement", "328-double"), "Stale evidence")
        (self.root / "unrelated.py").write_text("raise AssertionError")
        self.test.write_text(SOURCE)
        self.assertEqual(self.state(), "Verified")

    def test_incremental_verification_runs_only_changed_inputs(self):
        original = self.check("--verify")
        (self.root / "before").write_text(json.dumps(original))
        self.proposal["revision"] = "c" * 40
        self.save()
        self.assertFalse(self.check("--changed", "--verify")["requirements"])
        self.assertEqual(
            original["requirements"][0]["receipt"],
            self.check()["requirements"][0]["receipt"],
        )
        self.impl.write_text("def double(x): return x+x")
        changed = self.check("--verify", "--changed", "--baseline", "before")
        self.assertEqual(changed["requirements"][0]["change"], "Inputs changed")
        self.assertFalse(
            self.check("--baseline", "before", "--regressions")["requirements"]
        )
        self.impl.write_text("def double(x): return x")
        self.assertEqual(
            self.state("--verify", "--baseline", "before", "--regressions", code=1),
            "Failed",
        )
        (self.root / "broken").write_text(json.dumps(self.check(code=1)))
        self.assertFalse(
            self.check("--baseline", "broken", "--regressions")["requirements"]
        )

    def test_unittest_output_cannot_imply_success_or_hide_a_real_pass(self):
        noisy = SOURCE.replace(
            "scope = {}", "print('skipped=1', flush=True)\n        scope = {}"
        )
        self.test.write_text(noisy)
        self.assertEqual(self.state("--verify"), "Verified")
        self.test.write_text(
            SOURCE.replace("scope = {}", "import os\n        os._exit(0)")
        )
        self.assertEqual(self.state("--verify", code=1), "Missing test")

    def test_release_snapshot_must_match_pinned_files(self):
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=self.root, text=True
        ).strip()
        self.assertEqual(
            self.state("--verify", "--source-commit", revision), "Verified"
        )
        self.impl.write_text("def double(x): return x+x")
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "tools/hope_status.py",
                "--verify",
                "--source-commit",
                revision,
            ],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("double.py differs from", result.stderr)
        self.assertEqual(self.state(), "Stale evidence")
