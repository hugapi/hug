"""Check private Linux beta activation without installing packages."""

import contextlib
import hashlib
import io
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

BETA = Path(__file__).resolve().parents[1] / "tools/beta"
PROTOCOL = "3.0.0-alpha.3+protocol.28"
WHEELS = (
    "hug-3.0.0a3-cp311-abi3-linux_x86_64.whl",
    "hug_studio-0.1.0a2-py3-none-linux_x86_64.whl",
    "hug_flutter-0.1.0a2-py3-none-linux_x86_64.whl",
)


def receipt(directory, revision):
    wheels = {}
    for name in WHEELS:
        data = (revision + name).encode()
        sha = hashlib.sha256(data).hexdigest()
        wheels[name] = sha
        target = directory / "apps" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return {
        "platform": "linux-x86_64",
        "implementation": "CPython",
        "python": "3.12.16",
        "protocol_upgrade_and_rollback": "passed",
        "declared_commits": {"core": revision * 40, "studio": "c" * 40},
        "candidate": {
            "protocol": PROTOCOL,
            "wheel": {"name": WHEELS[0], "sha256": wheels[WHEELS[0]]},
        },
        "previews": {
            "native": "ready",
            "web": "ready",
            "protocol": PROTOCOL,
            "wheels": wheels,
        },
    }


@unittest.skipUnless(sys.platform == "linux", "Private beta is Linux-only")
class BetaLauncher(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="beta "))
        ).resolve()
        self.home = self.root / "private"
        self.state = self.home / "active.json"
        self.next = self.home / "next.json"
        self.versions = self.home / "versions"
        self.report = self.root / "report.json"
        self.artifacts = self.root / "wheels"
        self.stage("a", init=True)
        self.switch = runpy.run_path(str(self.home / "start"))["switch"]
        self.smoke = Mock()
        self.switch.__globals__["test"] = self.smoke
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_sdk_sets_are_independent_and_exact(self):
        launcher = self.switch.__globals__
        report = json.loads(self.next.read_text())
        for aws in (False, True):
            if aws:
                report["aws_sdk"] = launcher["AWS_SDK"]
            expected = launcher["validate"](report)
            pins = launcher["MCP_SDK"]
            report["mcp_sdk"] = pins.copy()
            self.assertEqual(launcher["validate"](report), expected | pins)
            report["mcp_sdk"].pop(next(iter(pins)))
            with self.assertRaisesRegex(ValueError, "MCP SDK"):
                launcher["validate"](report)
            del report["mcp_sdk"]

    def stage(self, revision, *, init=False, fail=False):
        source = self.artifacts / revision
        report = receipt(source, revision)
        self.report.write_text(json.dumps(report))
        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                BETA / "stage.py",
                *(["--init"] if init else []),
                self.home,
                self.report,
                source / "apps",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode == 0, not fail, result)
        return report

    def activate(self):
        self.switch("update")
        slot = self.versions / json.loads(self.state.read_bytes())["current"]
        self.assertEqual(
            json.loads((slot / "pair.json").read_bytes()),
            json.loads(self.next.read_bytes()),
        )
        return slot

    def test_requires_the_exact_flutter_wheels(self):
        validate = self.switch.__globals__["validate"]
        report = receipt(self.artifacts, "d")
        wheels = report["previews"]["wheels"]
        self.assertEqual(set(validate(report)), set(WHEELS))
        wheels["other-0-py3-none-any.whl"] = "e" * 64
        with self.assertRaises(ValueError):
            validate(report)
        del wheels["other-0-py3-none-any.whl"]
        wheels[WHEELS[-1]] = "bad"
        with self.assertRaises(ValueError):
            validate(report)
        del wheels[WHEELS[-1]]
        with self.assertRaises(ValueError):
            validate(report)

    def test_preview_metadata_cannot_replace_the_renderer_wheel(self):
        first = self.activate()
        self.stage("b")
        self.activate()
        before = self.state.read_bytes()
        self.smoke.reset_mock()
        for action, path in (("update", self.next), ("rollback", first / "pair.json")):
            report = json.loads(path.read_bytes())
            del report["previews"]["wheels"][WHEELS[-1]]
            path.write_text(json.dumps(report))
            pair = hashlib.sha256(path.read_bytes()).hexdigest()
            preview = self.home / "flutter-old"
            preview.mkdir(exist_ok=True)
            for name in ("dispatch.py", "preview.bash"):
                (preview / name).touch()
            (self.home / f"flutter-{pair}.json").write_text(
                json.dumps({"pair": pair, "bundle": preview.name})
            )
            with self.assertRaisesRegex(ValueError, "verified Linux pair"):
                self.switch(action)
            self.smoke.assert_not_called()
            self.assertEqual(self.state.read_bytes(), before)

    def test_unchanged_update_and_retested_rollback(self):
        first = self.activate()
        self.stage("b")
        second = self.activate()
        self.assertNotEqual(first, second)
        self.assertTrue((first / "pair.json").is_file())
        before = self.state.read_bytes()
        self.smoke.reset_mock()
        self.switch("update")
        self.smoke.assert_not_called()
        self.assertEqual(self.state.read_bytes(), before)
        self.switch("rollback")
        self.smoke.assert_called_once_with(first, PROTOCOL)
        self.assertEqual(
            json.loads(self.state.read_bytes()),
            {"current": first.name, "previous": second.name},
        )

    def test_hash_mismatch_does_not_start_installation(self):
        first = self.activate()
        before = self.state.read_bytes()
        report = self.stage("b")
        path = (
            self.home
            / "packages"
            / report["previews"]["wheels"][WHEELS[-1]]
            / WHEELS[-1]
        )
        path.write_bytes(b"incomplete")
        self.smoke.reset_mock()
        with self.assertRaisesRegex(ValueError, "Checksum"):
            self.switch("update")
        self.smoke.assert_not_called()
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(list(self.versions.iterdir()), [first])

    def test_invalid_receipt_cannot_substitute_a_different_wheel(self):
        report = json.loads(self.next.read_bytes())
        report["candidate"]["wheel"] = {
            "name": WHEELS[1],
            "sha256": report["previews"]["wheels"][WHEELS[1]],
        }
        self.next.write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            self.switch("update")
        self.smoke.assert_not_called()
        self.assertFalse(self.state.exists())

    def test_failure_removes_only_the_new_slot_and_preserves_active_state(self):
        first = self.activate()
        self.stage("b")
        second = self.activate()
        self.stage("c")
        before = self.state.read_bytes()
        self.smoke.side_effect = subprocess.CalledProcessError(1, "smoke")
        for action in ("update", "rollback"):
            with self.assertRaises(subprocess.CalledProcessError):
                self.switch(action)
            self.assertEqual(self.state.read_bytes(), before)
            self.assertCountEqual(self.versions.iterdir(), [first, second])

    def test_interrupted_state_publish_keeps_previous_selection(self):
        self.activate()
        self.stage("b")
        self.activate()
        before = self.state.read_bytes()
        files = set(self.home.iterdir())
        for operation in ("os.replace", "os.fsync"):
            with (
                patch(operation, side_effect=OSError("publish failed")),
                self.assertRaisesRegex(OSError, "publish failed"),
            ):
                self.switch("rollback")
            self.assertEqual(self.state.read_bytes(), before)
            self.assertEqual(set(self.home.iterdir()), files)

    def test_only_one_activation_can_run_at_a_time(self):
        import fcntl

        with (self.home / "switch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.switch("update")
        self.smoke.assert_not_called()
        self.assertFalse(self.state.exists())
        self.activate()

    def test_rollback_refuses_untrusted_slot_before_probe(self):
        first = self.activate()
        self.smoke.reset_mock()
        (self.versions / "pair-link").symlink_to(first, target_is_directory=True)
        for previous in ("../other", str(first), "pair-link"):
            before = json.dumps({"current": first.name, "previous": previous})
            self.state.write_text(before)
            with self.assertRaises(ValueError):
                self.switch("rollback")
            self.assertEqual(self.state.read_text(), before)
        self.smoke.assert_not_called()

    def test_staging_refuses_linked_destination_and_never_updates_projects(self):
        self.activate()
        before = self.state.read_bytes()
        staged = self.next.read_bytes()
        personal = self.home / "projects/shipping/file.py"
        personal.write_text("my work")
        other = self.root / "personal"
        other.mkdir()
        digest = hashlib.sha256(("b" + WHEELS[0]).encode()).hexdigest()
        (self.home / "packages" / digest).symlink_to(other, target_is_directory=True)
        self.stage("b", fail=True)
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual(self.next.read_bytes(), staged)
        self.stage("c")
        self.assertNotEqual(self.next.read_bytes(), staged)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(personal.read_text(), "my work")

    def test_init_rejects_linked_parent_before_installing_any_files(self):
        personal = self.root / "personal"
        personal.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(personal, target_is_directory=True)
        self.home = alias / "beta"
        self.stage("b", init=True, fail=True)
        self.assertEqual(list(personal.iterdir()), [])

    def test_update_refuses_linked_parent_or_wheel_even_with_matching_bytes(self):
        self.activate()
        before = self.state.read_bytes()
        report = self.stage("b")
        self.smoke.reset_mock()
        wheel = (
            self.home / "packages" / report["previews"]["wheels"][WHEELS[0]] / WHEELS[0]
        )
        for path in (self.versions, wheel.parent, wheel):
            moved = path.with_name(path.name + "-original")
            path.rename(moved)
            path.symlink_to(moved)
            with self.assertRaises(ValueError):
                self.switch("update")
            self.assertEqual(self.state.read_bytes(), before)
            path.unlink()
            moved.rename(path)
        self.smoke.assert_not_called()


class BetaVersions(unittest.TestCase):
    def test_matched_slots_and_mixed_refusal(self):
        versions = runpy.run_path(str(BETA / "smoke.py"))["versions"]
        old = ("3.0.0a2", "0.1.0a1", "0.1.0a1")
        new = ("3.0.0a3", "0.1.0a2", "0.1.0a2")
        for alpha, pair, other in ((2, old, new), (3, new, old)):
            tag = f"3.0.0-alpha.{alpha}+protocol.28"
            versions(tag, *pair)
            for index in range(3):
                mixed = list(pair)
                mixed[index] = other[index]
                with self.assertRaises(RuntimeError):
                    versions(tag, *mixed)
            with self.assertRaises(RuntimeError):
                versions(tag + "0", *pair)
