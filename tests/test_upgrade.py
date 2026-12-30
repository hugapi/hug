"""Regression checks for the offline two-wheel upgrade driver."""

import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

DRIVER = Path(__file__).resolve().parents[1] / "tools/check_upgrade.py"
OLD = "3.0.0-alpha.2 protocol 22"
NEW = "3.0.0-alpha.2 protocol 23"


def refusal(expected, actual):
    return (
        f"Expected Hug {expected} from the CLI. Found Python adapter {actual}, "
        f"extension {actual} in Python. Set HUG_PYTHON to the matching interpreter."
    )


class UpgradeGuard(unittest.TestCase):
    def setUp(self):
        self.marker = (
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "imported"
        )
        with patch.object(sys, "path", sys.path.copy()):
            self.verify = runpy.run_path(str(DRIVER))["verify_refusal"]

    def test_exact_protocol_and_remedy_required_in_both_directions(self):
        for expected, actual in ((OLD, NEW), (NEW, OLD)):
            message = refusal(expected, actual)
            ok = subprocess.CompletedProcess([], 1, "", message)
            self.verify(ok, self.marker, expected, actual)
            for diagnostic in (
                refusal(actual, expected),
                refusal(expected, actual + "0"),
                message.replace("HUG_PYTHON", "Python"),
                message.replace(f"adapter {actual}", f"adapter {expected}"),
                message.replace(f"extension {actual}", f"extension {expected}"),
            ):
                with (
                    self.subTest(diagnostic=diagnostic),
                    self.assertRaises(RuntimeError),
                ):
                    self.verify(
                        subprocess.CompletedProcess([], 1, "", diagnostic),
                        self.marker,
                        expected,
                        actual,
                    )

    def test_a_correct_message_cannot_mask_execution_or_a_failed_interpreter(self):
        message = refusal(OLD, NEW)
        for status, output in ((0, ""), (2, ""), (1, "45.0")):
            with (
                self.subTest(status=status, output=output),
                self.assertRaises(RuntimeError),
            ):
                self.verify(
                    subprocess.CompletedProcess([], status, output, message),
                    self.marker,
                    OLD,
                    NEW,
                )
        self.marker.touch()
        with self.assertRaises(RuntimeError):
            self.verify(
                subprocess.CompletedProcess([], 1, "", message), self.marker, OLD, NEW
            )


class ProtocolUpgrade(unittest.TestCase):
    def test_exact_trusted_pair(self):
        previous = os.environ.get("HUG_UPGRADE_PREVIOUS_WHEEL")
        current = os.environ.get("HUG_UPGRADE_CANDIDATE_WHEEL")
        if not previous and not current:
            self.skipTest("Set both HUG_UPGRADE_*_WHEEL paths to trusted local wheels.")
        self.assertTrue(previous and current, "Supply both wheel paths")

        def run(*args):
            return subprocess.run(
                [sys.executable, "-IB", DRIVER, *args],
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )

        ordinary = run(previous, current)
        self.assertEqual(ordinary.returncode, 2, ordinary)
        self.assertIn("newer release", ordinary.stderr)
        backwards = run("--protocol-upgrade", current, previous)
        self.assertEqual(backwards.returncode, 2, backwards)
        self.assertIn("newer protocol", backwards.stderr)
        result = run("--protocol-upgrade", previous, current)
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("pre-import refusal in both directions", result.stdout)
        self.assertIn("SQLite quote 45.0 and clean removal", result.stdout)


class ReleaseUpgrade(unittest.TestCase):
    def test_write_read_restore_and_reactivate(self):
        previous = os.environ.get("HUG_RELEASE_PREVIOUS_WHEEL")
        current = os.environ.get("HUG_RELEASE_CANDIDATE_WHEEL")
        if not previous and not current:
            self.skipTest("Set both HUG_RELEASE_*_WHEEL paths to trusted local wheels.")
        self.assertTrue(previous and current)
        result = subprocess.run(
            [sys.executable, "-IB", DRIVER, "--release-rollback", previous, current],
            check=False,
            capture_output=True,
            text=True,
            timeout=240,
        )
        self.assertEqual(result.returncode, 0, result)
        self.assertIn(
            "older reader, database restore and reactivation passed", result.stdout
        )
        self.assertIn("pre-import refusal in both directions", result.stdout)
