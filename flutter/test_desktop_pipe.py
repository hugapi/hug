"""Drive the native Dart transport against the Python desktop loop."""

import runpy
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DesktopPipe(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dart"), "Requires the Dart SDK")
    def test_stop_bypasses_pending_call_and_history_recovers(self):
        pipe = runpy.run_path(str(ROOT / "flutter/runtime.py"))["_explorer_pipe"]
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stopped = threading.Event()
        received = []

        class Session:
            def respond(self, message):
                op = message["request"]["op"]
                received.append(op)
                if op == "call":
                    (folder / "pending").touch()
                    return {"interrupted": stopped.wait(5)}
                if op == "stop":
                    stopped.set()
                    return {"stopped": True}
                return {"ready": op == "history"}

        with subprocess.Popen(
            ["dart", ROOT / "tools/hope/desktop_pipe.dart"],
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as client:
            timeout = threading.Timer(15, client.kill)
            timeout.start()
            try:
                self.assertTrue(pipe(Session(), client, 65536))
                self.assertEqual(client.wait(), 0)
            finally:
                timeout.cancel()
                if client.poll() is None:
                    client.kill()
        self.assertEqual(received, ["call", "stop", "history"])
