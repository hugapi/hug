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

    def test_repository_guide_covers_canonical_proposals(self):
        data = SCRIPT.parent / "hope"
        inventory = json.loads((data / "inventory.json").read_text())
        guide = json.loads((data / "guide.json").read_text())
        self.assertEqual(guide.keys(), inventory.keys())
        for field in ("purpose", "next"):
            texts = {entry[field].strip() for entry in guide.values()}
            self.assertNotIn("", texts)
            self.assertEqual(len(texts), len(inventory))

    def test_optional_guide_is_display_only(self):
        before = self.check("--verify")
        self.assertEqual(before.pop("guide"), {})
        entry = {"purpose": "Explain <calls>", "next": "Compare A & B"}
        path = self.data / "guide.json"
        path.write_text(json.dumps({"328": entry}))
        after = self.check("--html", "--hope", "328")
        self.assertEqual(after.pop("guide"), {"328": entry})
        self.assertEqual(after, before)
        page = (self.root / "target/hope/index.html").read_text()
        self.assertIn("Explain &lt;calls&gt;", page)
        self.assertIn("Suggested next step</b> · Compare A &amp; B", page)
        path.write_text(json.dumps({"328": dict(entry, next="Try again")}))
        self.assertFalse(self.check("--changed")["requirements"])
        self.assertEqual(self.state(), "Verified")
        (self.data / "requirements.json").write_text("[]")
        report = self.check("--html")
        self.assertEqual(report["unmapped"], ["328"])
        self.assertEqual(report["summary"], {})
        self.assertIn("Try again", (self.root / "target/hope/index.html").read_text())

    def test_guide_rejects_unknown_or_incomplete_entries(self):
        entry = {"purpose": "Explain calls", "next": "Compare results"}
        for key, value in [("329", entry), ("328", dict(entry, next=" "))]:
            (self.data / "guide.json").write_text(json.dumps({key: value}))
            result = subprocess.run(
                [sys.executable, "-I", "tools/hope_status.py"],
                check=False,
                cwd=self.root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn(f"Invalid proposal guide entry for {key}", result.stderr)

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
        skipped = self.check("--verify", code=1)["requirements"][0]
        self.assertEqual(skipped["state"], "Skipped")
        self.assertEqual(skipped["reason"], "fixture")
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
        args = "--verify", "--proposals", "."
        missing = self.check(*args, code=1)["requirements"][0]
        self.assertEqual(missing["state"], "Stale evidence")
        self.assertIn("Missing proposal", missing["reason"])
        self.assertIn(self.proposal["path"], missing["reason"])
        proposal = self.root / self.proposal["path"]
        proposal.parent.mkdir(parents=True)
        proposal.write_text("Revised draft")
        edited = self.check(*args, code=1)["requirements"][0]
        self.assertEqual(edited["state"], "Stale evidence")
        self.assertIn("Changed proposal", edited["reason"])
        self.assertEqual(edited["receipt"], missing["receipt"])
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

    def test_stale_reason_names_only_changed_inputs(self):
        self.check("--verify")
        self.impl.write_text("def double(x): return x+x")
        row = self.check("--changed")["requirements"][0]
        self.assertIn("double.py", row["reason"])
        self.assertNotIn("test_double.py", row["reason"])
        self.row["gap"] = "Review again"
        self.proposal["sha256"] = "e" * 64
        self.save()
        self.test.write_text(SOURCE + "\n")
        reason = self.check("--changed")["requirements"][0]["reason"]
        self.assertIn("proposal", reason)
        self.assertIn("mapping", reason)
        self.assertIn("tests/test_double.py", reason)

    def test_changed_verifier_requires_fresh_execution(self):
        baseline = self.check("--verify")
        (self.root / "baseline").write_text(json.dumps(baseline))
        with (self.root / "tools/hope_status.py").open("a") as script:
            script.write("\n# New verifier revision\n")
        stale = self.check("--changed")["requirements"][0]
        self.assertEqual(stale["state"], "Stale evidence")
        self.assertIn("Verifier changed", stale["reason"])
        fresh = self.check("--changed", "--verify", "--baseline", "baseline")
        self.assertEqual(fresh["summary"], {"Verified": 1})
        self.assertEqual(fresh["requirements"][0]["change"], "Inputs changed")
        self.assertFalse(self.check("--changed")["requirements"])

    def test_receipt_identifies_verifier_at_startup(self):
        import hashlib

        script = self.root / "tools/hope_status.py"
        original = hashlib.sha256(script.read_bytes()).hexdigest()
        self.impl.write_text(
            "with open('tools/hope_status.py', 'a') as script:\n"
            "    script.write('# replacement during execution\\n')\n"
            "def double(x): return x*2\n"
        )
        row = self.check("--verify")["requirements"][0]
        self.assertEqual(row["state"], "Verified")
        self.assertEqual(row["receipt"]["verifier_sha256"], original)
        self.assertEqual(self.state("--changed"), "Stale evidence")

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
            artifact={"build": "e" * 64},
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
        (self.data / "inventory.json").write_text("{}")
        args = "--baseline", "before.json", "--regressions"
        for option, value in (("--requirement", "328-double"), ("--hope", "328")):
            with self.subTest(option=option):
                result = self.check(*args, option, value, code=1)
                self.assertEqual(result["removed"], ["328-double"])
                self.assertFalse(result["requirements"])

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

    def mixed_check(self, suite, name):
        import runpy
        from unittest.mock import Mock, patch
        from zipfile import ZipFile

        module = runpy.run_path(str(self.data.parent / SCRIPT.name))
        path = self.root / name
        path.parent.mkdir(parents=True)
        if suite == "browser":
            path.write_text(SOURCE)
            selector = "Case.test_double"
        else:
            path.write_text("testWidgets('double', () {});")
            selector = "double"
        test = f"{name}::{selector}"
        self.row.update(suite=suite, tests=[test])
        self.save()
        cli = "hug.exe" if os.name == "nt" else "hug"
        package = "hug/_native.so"
        (self.root / "hug").mkdir()
        (self.root / "bin").mkdir()
        (self.root / package).write_bytes(b"extension")
        (self.root / "bin" / cli).write_bytes(b"launcher")
        core = self.root / "core.whl"
        with ZipFile(core, "w") as wheel:
            wheel.writestr(package, b"extension")
            wheel.writestr(f"hug-1.data/scripts/{cli}", b"launcher")
        dist = Mock(version="1", files=[package, f"bin/{cli}"])
        dist.locate_file.side_effect = self.root.joinpath
        command = module["test_command"](suite, test)
        if suite == "browser":
            command[3] = "<UNITTEST_RUNNER>"
        run = Mock(
            return_value={
                "test": test,
                "command": command,
                "state": "Verified",
                "exit": 0,
                "output_sha256": "e" * 64,
            }
        )

        def verify(renderer=None):
            with (
                patch("importlib.metadata.distribution", return_value=dist),
                patch.object(sys, "executable", str(self.root / "bin/python")),
                patch.dict(module["verify"].__globals__, run_test=run),
            ):
                receipt = module["verify"](
                    self.row,
                    module["fingerprint"](self.row, self.proposal),
                    core,
                    None,
                    renderer,
                )
            directory = self.root / "target/hope/receipts"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "328-double.json").write_text(json.dumps(receipt))
            return receipt["state"]

        return verify, run, core

    def test_saved_document_uses_installed_core(self):
        verify, run, core = self.mixed_check(
            "flutter", "flutter/test/saved_document_test.dart"
        )
        self.assertEqual(verify(), "Verified")
        self.assertEqual(self.state("--wheel", core), "Verified")
        original = core.read_bytes()
        core.write_bytes(b"replacement")
        self.assertEqual(self.state("--wheel", core), "Stale evidence")
        core.write_bytes(original)
        (self.root / "hug/_native.so").write_bytes(b"wrong extension")
        self.assertEqual(verify(), "Environment unavailable")
        run.assert_called_once()

    def test_renderer_payload_and_receipt_must_match_selected_wheel(self):
        from zipfile import ZipFile

        verify, run, core = self.mixed_check(
            "browser", "browser_tests/test_flutter_accessibility.py"
        )
        renderer = self.root / "renderer.whl"
        asset = self.root / "hug_flutter/build/web/main.dart.js"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"app")
        with ZipFile(renderer, "w") as wheel:
            wheel.write(asset, asset.relative_to(self.root))
        self.assertEqual(verify(), "Verified")
        self.assertEqual(self.state(), "Verified")
        flags = ("--wheel", core, "--renderer-wheel", renderer)
        self.assertEqual(self.state(*flags), "Stale evidence")
        self.assertEqual(verify(renderer), "Verified")
        self.assertEqual(self.state(*flags), "Verified")
        with ZipFile(renderer, "a") as wheel:
            wheel.comment = b"another build"
        self.assertEqual(self.state(*flags), "Stale evidence")
        extra = asset.with_name("extra.js")
        extra.write_bytes(b"untracked")
        self.assertEqual(verify(renderer), "Environment unavailable")
        extra.unlink()
        asset.write_bytes(b"other")
        self.assertEqual(verify(renderer), "Environment unavailable")
        self.assertEqual(run.call_count, 2)

    def test_paired_studio_executable_changes_independently_of_core(self):
        import hashlib

        self.test.rename(self.test.with_name("test_studio_compatibility.py"))
        self.row["tests"] = ["tests/test_studio_compatibility.py::Case.test_double"]
        self.save()
        self.check("--verify")
        # Reuse a real test observation with synthetic installed identities.
        self.row["suite"] = "installed"
        self.save()
        path = self.root / "target/hope/receipts/328-double.json"
        receipt = json.loads(path.read_text())
        receipt["inputs"] = self.check()["requirements"][0]["inputs"]
        artifact = receipt["artifact"] = {
            "installed_sha256": "c" * 64,
            "cli_sha256": "d" * 64,
        }
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.state(), "Stale evidence")
        editor = self.root / "hug-studio"
        editor.write_bytes(b"paired")
        artifact["studio_sha256"] = hashlib.sha256(editor.read_bytes()).hexdigest()
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.state("--studio-launcher", editor), "Verified")
        editor.write_bytes(b"replacement")
        self.assertEqual(self.state("--studio-launcher", editor), "Stale evidence")

    def test_changed_test_does_not_retain_its_receipt(self):
        self.assertEqual(self.state("--verify"), "Verified")
        self.test.write_text(SOURCE.replace("(2),4", "(2),5"))
        self.assertEqual(self.state("--requirement", "328-double"), "Stale evidence")
        (self.root / "unrelated.py").write_text("raise AssertionError")
        self.test.write_text(SOURCE)
        self.assertEqual(self.state(), "Verified")

    def test_incompatible_verification_filters_are_not_a_pass(self):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "tools/hope_status.py",
                "--verify",
                "--requirement",
                "328-double",
                "--suite",
                "installed",
            ],
            cwd=self.root,
            text=True,
            check=False,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("No selected requirement matches", result.stderr)
        self.assertEqual(self.state(), "Missing evidence")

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

    def test_unevaluated_mapping_and_partial_coverage_are_visible(self):
        report = self.check()
        (self.root / "before").write_text(json.dumps(report))
        self.row["description"] = "Change scope before first run"
        self.save()
        changed = self.check("--changed", "--baseline", "before")
        self.assertEqual(changed["requirements"][0]["change"], "Inputs changed")
        verified = self.check("--verify", "--html")
        coverage = verified["coverage"]["328"]
        self.assertEqual(coverage["mapping"], "Partial")
        self.assertTrue(coverage["unmapped_sections"])
        self.assertEqual(coverage["verified_by_suite"], {"checkout": 1})
        self.assertIn(
            "Partial mapping", (self.root / "target/hope/index.html").read_text()
        )

    def test_invalid_receipt_cannot_hide_report_or_imply_pass(self):
        original = self.check("--verify")["requirements"][0]["receipt"]
        file = self.root / "target/hope/receipts/328-double.json"
        for bad in [
            "{",
            "null",
            json.dumps(original | {"results": None}),
            json.dumps(original | {"manual": {}}),
            json.dumps(original | {"revision": "1" * 41}),
            json.dumps(
                original
                | {"results": [original["results"][0] | {"output_sha256": "present"}]}
            ),
        ]:
            with self.subTest(receipt=bad):
                file.write_text(bad)
                self.assertEqual(self.state("--html", code=1), "Contradictory evidence")
        self.assertEqual(self.state("--verify", "--changed"), "Verified")

    def test_render_receipt_is_not_a_manual_verdict(self):
        import hashlib

        self.row.update(
            suite="manual",
            tests=[],
            renders=["native", "web"],
            state="Manual verification required",
        )
        self.save()
        self.assertEqual(self.state(), "Manual verification required")
        self.assertEqual(self.state("--check-renders", code=1), "Missing evidence")
        template = self.check("--manual-template", "328-double")
        folder = self.root / "target/hope/receipts"
        folder.mkdir(parents=True)
        record = folder / "328-double.json"
        wheel = self.root / "fixture.whl"
        wheel.write_bytes(b"build")
        template.update(
            revision="d" * 40,
            observed="2026-12-28T14:20:00+00:00",
            platform="test",
            artifact={
                "wheel_sha256": hashlib.sha256(b"build").hexdigest(),
                "renderer_sha256": hashlib.sha256(b"renderer").hexdigest(),
            },
        )
        info = template["manual"]
        for name, item in {"session": info, **info["renders"]}.items():
            asset = folder / name
            asset.write_bytes(name.encode())
            item.update(
                file=name,
                sha256=hashlib.sha256(asset.read_bytes()).hexdigest(),
                steps="Double two",
                actual="4",
            )
            if name != "session":
                item["state"] = "Verified"
        record.write_text(json.dumps(template))
        pending = self.check("--verify")
        self.assertEqual(pending["summary"], {"Manual verification required": 1})
        (self.root / "pending").write_text(json.dumps(pending))
        record.unlink()
        changed = self.check("--changed", "--baseline", "pending")
        self.assertEqual(changed["requirements"][0]["change"], "Inputs changed")
        template["state"] = "Verified"
        record.write_text(json.dumps(template))
        self.assertEqual(self.state(code=1), "Contradictory evidence")
        info["observer"] = "Fixture"
        record.write_text(json.dumps(template))
        report = self.check("--wheel", wheel, "--suite", "manual", "--html")
        self.assertEqual(report["verified_by_suite"], {"manual": 1})
        self.assertIn(
            "Manual judgment by Fixture",
            (self.root / "target/hope/index.html").read_text(),
        )
        renderer = self.root / "renderer.whl"
        renderer.write_bytes(b"renderer")
        self.assertEqual(self.state("--renderer-wheel", renderer), "Verified")
        renderer.write_bytes(b"other")
        self.assertEqual(self.state("--renderer-wheel", renderer), "Stale evidence")
        wheel.write_bytes(b"other")
        self.assertEqual(self.state("--wheel", wheel), "Stale evidence")
        web = folder / "web"
        web.write_bytes(b"edited")
        self.assertEqual(self.state(), "Stale evidence")
        web.unlink()
        web.symlink_to("native")
        self.assertEqual(self.state(), "Missing evidence")
        for render in [
            {"native": info["renders"]["native"]},
            {"native": info["renders"]["native"], "web": info["renders"]["native"]},
            info["renders"] | {"web": info["renders"]["web"] | {"state": "Failed"}},
            info["renders"] | {"web": info["renders"]["web"] | {"file": "../web"}},
        ]:
            record.write_text(
                json.dumps(template | {"manual": info | {"renders": render}})
            )
            self.assertEqual(self.state(code=1), "Contradictory evidence")
        template["artifact"] = {"build": "trust me"}
        record.write_text(json.dumps(template))
        self.assertEqual(self.state(code=1), "Contradictory evidence")

    def test_parameterized_widget_requires_each_named_case(self):
        self.row.update(
            suite="flutter",
            flutter_template="Show $kind result",
            tests=[
                "flutter/test/fixture.dart::Show number result",
                "flutter/test/fixture.dart::Show bytes result",
            ],
        )
        self.save()
        file = self.root / "flutter/test/fixture.dart"
        file.parent.mkdir(parents=True)
        source = """for (final kind in ['number', 'bytes']) {
  testWidgets('Show $kind result', (t) async {});
}"""
        file.write_text(source)
        self.assertEqual(self.state(), "Missing evidence")
        file.write_text(source.replace("bytes", "image"))
        self.assertEqual(self.state(code=1), "Missing test")
        file.write_text(source.replace("Show $kind", "Show one $kind"))
        self.assertEqual(self.state(code=1), "Missing test")

        self.row["tests"] = ["flutter/test/fixture.dart::Show 375.0 result"]
        self.save()
        file.write_text(source.replace("'bytes'", "375.0"))
        self.assertEqual(self.state(), "Missing evidence")
        file.write_text(source.replace("'bytes'", "1375.0"))
        self.assertEqual(self.state(code=1), "Missing test")

    def test_shared_test_conflict_survives_filters_and_recovers(self):
        self.test.write_text(
            SOURCE.replace(
                "scope = {}",
                """marker = pathlib.Path("flake")
        if marker.exists():
            marker.unlink()
            self.fail("inconsistent fixture")
        marker.touch()
        scope = {}""",
            )
        )
        other = self.row | {"id": "328-other", "description": "Second contract"}
        (self.data / "requirements.json").write_text(json.dumps([self.row, other]))
        result = self.check("--verify", code=1)
        self.assertEqual(result["summary"], {"Contradictory evidence": 2})
        self.assertIn("328-other", result["requirements"][0]["reason"])
        self.assertEqual(
            self.state("--requirement", "328-double", "--unverified", code=1),
            "Contradictory evidence",
        )
        self.assertEqual(len(self.check("--changed", code=1)["requirements"]), 2)
        self.test.write_text(SOURCE)
        self.assertEqual(
            self.check("--changed", "--verify")["summary"], {"Verified": 2}
        )

    def test_blank_render_does_not_support_a_successful_driver(self):
        import hashlib

        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow required for screenshot checks")
        self.row.update(
            suite="manual",
            tests=[],
            renders=["web"],
            state="Manual verification required",
        )
        self.save()
        template = self.check("--manual-template", "328-double")
        folder = self.root / "target/hope/receipts"
        folder.mkdir(parents=True)
        record = folder / "328-double.json"
        template.update(
            revision="d" * 40,
            observed="2026-12-28T14:20:00+00:00",
            platform="Chromium",
            artifact={"wheel_sha256": "e" * 64, "renderer_sha256": "f" * 64},
        )
        info = template["manual"]
        transcript = folder / "driver.log"
        transcript.write_bytes(b"success")
        info.update(
            file=transcript.name,
            sha256=hashlib.sha256(transcript.read_bytes()).hexdigest(),
            steps="Double two",
            actual="Driver reports four",
        )
        capture = folder / "result.png"

        def retain():
            info["renders"]["web"].update(
                file=capture.name,
                sha256=hashlib.sha256(capture.read_bytes()).hexdigest(),
                steps="Type two",
                actual="Four",
                state="Verified",
            )
            record.write_text(json.dumps(template))

        capture.write_bytes(b"not a screenshot")
        retain()
        self.assertEqual(
            self.state("--check-renders", code=1), "Contradictory evidence"
        )
        pixels = Image.new("RGBA", (20, 20), "white")
        pixels.putpixel((1, 1), (0, 0, 0, 0))
        pixels.save(capture)
        retain()
        self.assertEqual(self.state(), "Manual verification required")
        self.assertEqual(
            self.state("--check-renders", code=1), "Contradictory evidence"
        )
        pixels.putpixel((1, 1), (0, 0, 0, 255))
        pixels.save(capture)
        retain()
        self.assertEqual(
            self.state("--check-renders", "--html"), "Manual verification required"
        )
        page = self.root / "target/hope/index.html"
        self.assertIn(capture.as_uri(), page.read_text())
        self.assertIn("Inspect web capture", page.read_text())
        self.assertNotIn("Manual judgment by", page.read_text())
        info.update(observer="Fixture", actual="Result is visually clipped")
        template["state"] = "Failed"
        retain()
        self.assertEqual(self.state("--check-renders", code=1), "Failed")
        capture.write_bytes(b"broken")
        self.assertEqual(
            self.state("--html", "--check-renders", code=1), "Stale evidence"
        )
        self.assertNotIn(capture.as_uri(), page.read_text())

    def test_receipt_for_a_different_command_never_counts(self):
        self.check("--verify")
        path = self.root / "target/hope/receipts/328-double.json"
        receipt = json.loads(path.read_text())
        receipt["results"][0]["command"][-1] = "test_double.Case.test_unrelated"
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.state(code=1), "Contradictory evidence")

    def test_widget_success_requires_the_selected_case_and_clean_suite(self):
        import runpy

        outcome = runpy.run_path(str(SCRIPT))["widget_outcome"]

        def observed(*events):
            return outcome("\n".join(map(json.dumps, events)), "Double")

        start = {"type": "testStart", "test": {"id": 7, "name": "Double"}}
        end = {"type": "testDone", "testID": 7, "skipped": False, "result": "success"}
        done = {"type": "done", "success": True}
        self.assertEqual(observed(start, end, done), "Verified")
        self.assertEqual(observed(start, end | {"skipped": True}, done), "Skipped")
        self.assertEqual(observed(done), "Missing test")
        self.assertEqual(observed(start, end, done | {"success": False}), "Failed")
        self.assertEqual(observed(start, end), "Contradictory evidence")
        self.assertEqual(observed(start, end, end, done), "Contradictory evidence")
