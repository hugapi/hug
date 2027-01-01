"""Check candidate receipt composition without installing wheels or opening sockets."""

import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

DRIVER = Path(__file__).resolve().parents[1] / "tools/check_candidate.py"


@unittest.skipUnless(DRIVER.is_file(), "Checkout-only candidate verifier")
class Candidate(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="pair check "))
        ).resolve()
        self.main = runpy.run_path(str(DRIVER))["main"]
        wheel = self.main.__globals__["wheel"]
        dist = self.root / "dist"
        dist.mkdir()
        self.core = dist / "hug_dev-3.0.0a2-cp311-abi3-example.whl"
        self.previous = self.root / self.core.name
        self.source = dist / "hug_dev-3.0.0a2.tar.gz"
        self.source.write_bytes(b"source")
        self.previous.write_bytes(b"previous")
        self.pure = [
            dist / f"{n}-3.0.0a2-py3-none-any.whl"
            for n in ("hug", "hug_cli", "hug_storage", "hug_tui")
        ]
        for path in self.pure:
            path.write_bytes(path.name.encode())
        with ZipFile(self.core, "w") as archive:
            name = "hug.exe" if os.name == "nt" else "hug"
            archive.writestr(f"hug_dev-3.0.0a2.data/scripts/{name}", b"cli")
        self.extras = [
            self.root / f"{key}-example.whl" for key in ("hug_studio", "hug_flutter")
        ]
        for path in self.extras:
            path.write_bytes(path.name.encode())
        manual = self.root / "manual"
        manual.mkdir()
        (manual / "index.html").write_text("shipping")
        self.receipt = wheel["distribution"](dist) | {
            "protocol": "3.0.0-alpha.2+protocol.27",
            "manual": wheel["manual_identity"](manual),
        }
        receipt = self.root / "receipt.json"
        receipt.write_text(json.dumps(self.receipt))
        self.output = self.root / "result.json"
        self.args = list(
            map(
                str,
                [
                    dist,
                    "--receipt",
                    receipt,
                    "--previous",
                    self.previous,
                    "--studio",
                    self.extras[0],
                    "--flutter",
                    *self.extras[1:],
                    "--output",
                    self.output,
                ],
            )
        )
        self.pair = Mock(
            return_value={
                "protocol": self.receipt["protocol"],
                "web": "ready",
                "native": "ready",
                "wheels": {
                    p.name: wheel["artifact"](p)["sha256"]
                    for p in [self.core, *self.pure, *self.extras]
                },
            }
        )
        self.enterContext(patch.dict(self.main.__globals__, verify_pair=self.pair))
        self.run_check = self.enterContext(
            patch.object(subprocess, "run", side_effect=self.command)
        )

    def command(self, args, **kwargs):
        self.assertTrue(kwargs["check"])
        if "--manual" in args:
            self.assertEqual(args[0].read_bytes(), b"cli")
            args[-1].mkdir()
            (args[-1] / "index.html").write_text("shipping")
        else:
            self.assertEqual(
                args,
                [
                    sys.executable,
                    "-IB",
                    DRIVER.with_name("check_upgrade.py"),
                    getattr(self, "upgrade_mode", "--protocol-upgrade"),
                    self.previous,
                    self.core,
                ],
            )

    def refuse(self, message):
        with (
            contextlib.redirect_stderr(io.StringIO()) as error,
            self.assertRaises(SystemExit) as exit_code,
        ):
            self.main(self.args)
        self.assertNotEqual(exit_code.exception.code, 0)
        self.assertIn(message, error.getvalue())
        self.assertFalse(self.output.exists())

    def test_new_release_requires_rollback(self):
        self.upgrade_mode = "--release-rollback"
        self.main([*self.args, "--release-upgrade"])
        self.assertEqual(json.loads(self.output.read_text())["upgrade_mode"], "release")
        self.assertEqual(
            json.loads(self.output.read_text())["protocol_upgrade_and_rollback"],
            "passed",
        )

    def test_exact_candidate_used_everywhere_and_only_explicit_provenance(self):
        self.main([*self.args, "--studio-commit", "a" * 40])
        self.assertEqual(self.run_check.call_count, 2)
        self.pair.assert_called_once_with(
            self.core, self.extras[0], flutter=self.extras[1]
        )
        text = self.output.read_text()
        self.assertNotIn(self.root.name, text)
        result = json.loads(text)
        self.assertEqual(result["declared_commits"], {"studio": "a" * 40})
        self.assertEqual(result["upgrade_mode"], "protocol")
        self.assertEqual(result["candidate"], self.receipt)
        self.assertEqual(result["previews"], self.pair.return_value)
        self.assertNotEqual(
            result["previous"]["sha256"], self.receipt["wheel"]["sha256"]
        )
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.main(self.args)
        self.assertEqual(self.output.read_text(), text)
        self.assertEqual(self.run_check.call_count, 2)

    def test_retired_renderer_option_is_not_accepted(self):
        self.args[self.args.index("--flutter")] = "--qt"
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.main(self.args)
        self.pair.assert_not_called()

    def test_changed_distribution_fails_before_execution(self):
        for path in (self.core, self.source):
            data = path.read_bytes()
            path.write_bytes(data + b"!")
            self.refuse("Distribution changed")
            path.write_bytes(data)
        self.run_check.assert_not_called()

    def test_compare_multiple_receipts_without_loading_foreign_wheels(self):
        expected = []
        for tag, digit in (("win_amd64", "1"), ("macosx_11_0_arm64", "2")):
            artifact = {
                "name": self.core.name.replace("example", tag),
                "sha256": digit * 64,
            }
            expected.append(artifact)
            path = self.root / f"{tag}.json"
            other = self.receipt | {
                "wheel": artifact,
                "sdist": self.receipt["sdist"] | {"sha256": "a" * 64},
            }
            path.write_text(json.dumps(other))
            self.args.extend(["--platform-receipt", str(path)])
        self.main(self.args)
        self.assertEqual(self.run_check.call_count, 2)
        result = json.loads(self.output.read_bytes())
        self.assertEqual(result["compared_platform_wheels"], expected)

    def test_platform_drift_stops_before_install_or_preview(self):
        path = self.root / "platform.json"
        self.args.extend(["--platform-receipt", str(path)])
        manual = self.receipt["manual"]
        for key, value, message in (
            ("protocol", "different", "protocol differs"),
            ("manual", manual | {"files": float(manual["files"])}, "nonempty manual"),
            ("manual", manual | {"files": 2}, "manual differs"),
            ("manual", manual | {"sha256": "a" * 64}, "manual differs"),
            (
                "sdist",
                self.receipt["sdist"] | {"name": "hug_dev-3.0.0a1.tar.gz"},
                "same release",
            ),
            (
                "wheel",
                self.receipt["wheel"] | {"name": "../foreign.whl"},
                "same release",
            ),
            ("wheel", None, "SHA-256"),
        ):
            with self.subTest(key=key, value=value):
                path.write_text(json.dumps(self.receipt | {key: value}))
                self.refuse(message)
        self.run_check.assert_not_called()
        self.pair.assert_not_called()

    def test_wrong_manual_blocks_pair_verification(self):
        self.receipt["manual"]["files"] += 1
        (self.root / "receipt.json").write_text(json.dumps(self.receipt))
        self.refuse("manual differs")
        self.pair.assert_not_called()

    def test_upgrade_failure_stops_before_editor(self):
        self.run_check.side_effect = subprocess.CalledProcessError(1, "upgrade")
        self.refuse("upgrade")
        self.pair.assert_not_called()

    def test_unverified_pair_cannot_produce_receipt(self):
        for mismatch in (
            {"native": "not requested"},
            {"web": "failed"},
            {"protocol": "3.0.0-alpha.2+protocol.26"},
            {"wheels": {}},
        ):
            with (
                self.subTest(mismatch=mismatch),
                patch.dict(self.pair.return_value, mismatch),
            ):
                self.refuse("Expected previews")

    def test_changed_inputs_after_preview_prevent_success(self):
        for path in [self.core, self.source, self.previous, *self.extras]:
            with self.subTest(name=path.name):
                data = path.read_bytes()

                def change(*_, path=path, data=data, **kwargs):
                    path.write_bytes(data + b"!")
                    return self.pair.return_value

                self.pair.side_effect = change
                self.refuse("changed")
                path.write_bytes(data)
