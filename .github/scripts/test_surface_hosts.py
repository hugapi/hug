"""Portable checks for host-trial assertions. Do not install or launch anything."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import surface_hosts as hosts


class TestTrial(unittest.TestCase):
    def test_no_local_installation(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(hosts, "run") as run:
            for host in ("windows", "macos", "ios"):
                with self.assertRaisesRegex(RuntimeError, "disposable"):
                    hosts.main(host)
            run.assert_not_called()

    def test_installed_document_and_board_are_checked_independently(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            asset = root / "data/flutter_assets/surface.json"
            asset.parent.mkdir(parents=True)
            document = {"title": "First"}
            asset.write_text(json.dumps(document))
            hosts.verify_document(root, document)
            with self.assertRaisesRegex(RuntimeError, "differs"):
                hosts.verify_document(root, {"title": "Second"})
            board = root / hosts.BOARD
            with self.assertRaises(FileNotFoundError):
                hosts.retained(board, True)
            board.parent.mkdir(parents=True)
            hosts.retained(board, True)
            hosts.retained(board)
            with self.assertRaises(FileExistsError):
                hosts.retained(board, True)
            board.write_bytes(b"[]")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                hosts.retained(board)

    def test_exit_precedes_timeout(self):
        with patch("subprocess.Popen") as child:
            child.poll.return_value = 17
            with self.assertRaisesRegex(RuntimeError, "exited during launch .*17"):
                hosts.ready([], "unused", 0, timeout=0, process=child)

    def test_fresh_frame_for_each_build_and_card(self):
        with tempfile.TemporaryDirectory() as d:
            board = Path(d) / "trip.json"
            board.write_bytes(hosts.MARKER)
            for stage, value in enumerate(("1:fixture", "2:retained", "1:retained")):
                signal = str(stage) * 32
                with self.assertRaisesRegex(RuntimeError, "did not render"):
                    hosts.ready([board], signal, stage, timeout=0)
                marker = board.with_name("ready-" + signal)
                marker.write_text("wrong")
                with self.assertRaisesRegex(RuntimeError, "Wrong Canvas"):
                    hosts.ready([board], signal, stage, timeout=0)
                marker.write_text(value)
                self.assertEqual(hosts.ready([board], signal, stage, timeout=0), board)

    def test_delete_only_the_created_simulator_after_boot_failure(self):
        listing = {
            "devices": {
                "com.apple.CoreSimulator.SimRuntime.iOS-18-0": [
                    {
                        "deviceTypeIdentifier": "com.apple.CoreSimulator.SimDeviceType.iPhone-16"
                    }
                ]
            }
        }
        with patch.object(
            hosts,
            "sim",
            side_effect=[
                json.dumps(listing),
                "new-id",
                RuntimeError("boot failed"),
                "",
                "",
            ],
        ) as sim:
            with self.assertRaisesRegex(RuntimeError, "boot failed"), hosts.simulator():
                self.fail("Boot failure was ignored")
            self.assertEqual(
                [c.args for c in sim.call_args_list[-2:]],
                [("shutdown", "new-id"), ("delete", "new-id")],
            )


if __name__ == "__main__":
    unittest.main()
