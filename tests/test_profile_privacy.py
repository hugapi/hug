"""The profiler's file format must stay outside the asset allowlist."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from test_runtime import HUG, api_request


class ProfilePrivacyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "public").mkdir()
        self.app = self.root / "app.py"
        self.env = dict(os.environ, HUG_PYTHON=sys.executable)
        self.command = [HUG, "profile", "app.py", "--export"]

    def test_reject_ambiguous_or_servable_filename_before_import(self):
        self.app.write_text('open("imported", "w").close()\n')
        for name in (
            "public/profile.js",
            "public/profile.jsonl.css",
            "public/profile.JSONL",
            "public/profile.jsonl/",
            "public/profile.jsonl/.",
        ):
            with self.subTest(name=name):
                run = subprocess.run(
                    [*self.command, name],
                    check=False,
                    cwd=self.root,
                    env=self.env,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                self.assertEqual(run.returncode, 2, run)
                self.assertIn(".jsonl", run.stderr)
                self.assertFalse((self.root / "imported").exists())
                self.assertEqual(list((self.root / "public").iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "Graceful shutdown via SIGINT")
    def test_profile_is_not_an_asset_and_final_snapshot_is_redacted(self):
        self.app.write_text(
            """import hug

hug.assets("/assets", directory="public")

@hug.get("/echo")
def echo(note: str):
    raise RuntimeError(note)
"""
        )
        output = self.root / "public" / "profile.jsonl"
        child = subprocess.Popen(
            [*self.command, "public/profile.jsonl"],
            cwd=self.root,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            lines = []
            reader = Thread(
                target=lambda: lines.append(child.stdout.readline()), daemon=True
            )
            reader.start()
            reader.join(10)
            self.assertTrue(lines and lines[0].startswith("http://127.0.0.1:"))
            host = urlsplit(lines[0].strip()).netloc
            # A third sample requires the pending snapshot on graceful shutdown.
            for _ in range(3):
                self.assertEqual(api_request(host, "/echo?note=private-note")[0], 500)
            self.assertEqual(api_request(host, "/assets/profile.jsonl")[0], 404)
            child.send_signal(signal.SIGINT)
            _, log = child.communicate(timeout=5)
            self.assertEqual(child.returncode, 0, log)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate(timeout=5)
        contents = output.read_text(encoding="utf-8")
        self.assertNotIn("private-note", contents)
        self.assertNotIn("RuntimeError", contents)
        self.assertNotIn("private-note", log)
        self.assertNotIn("Traceback", log)
        rows = [json.loads(line) for line in contents.splitlines()]
        self.assertEqual([row["requests"] for row in rows], [1, 2, 3])
        self.assertEqual({row["route"] for row in rows}, {"/echo"})
