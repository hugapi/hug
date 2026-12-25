"""Exercise dev reload across real process and loopback boundaries."""

import os
import signal
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT = Path(sysconfig.get_path("scripts")) / (
    "hug.exe" if os.name == "nt" else "hug"
)
HUG = Path(os.environ.get("HUG_BIN", DEFAULT)).resolve()

APP = """import atexit, time, hug
from pathlib import Path

def event(label):
    with Path("events").open("a") as file:
        print(label, file=file)

event("start N")
atexit.register(event, "stop N")

@hug.get("/version")
def version():
    return N

@hug.post("/write")
def write():
    event("begin N")
    while not Path("release").exists():
        time.sleep(0.01)
    event("written N")
    return N
"""


class ReloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hug dev ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "app.py"
        self.out = self.root / "out"
        self.err = self.root / "err"
        self.events = self.root / "events"
        self.save(APP.replace("N", "1"))
        with self.out.open("wb") as out, self.err.open("wb") as err:
            self.child = subprocess.Popen(
                [HUG, "dev", "app.py"],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                stdout=out,
                stderr=err,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                if os.name == "nt"
                else 0,
            )
        self.addCleanup(self.stop)
        self.wait_for(lambda: self.out.read_text().startswith("http://127.0.0.1:"))
        self.host = urlsplit(self.out.read_text().splitlines()[0]).netloc
        self.assertEqual(self.request(), (200, b"1"))

    def stop(self):
        if self.child.poll() is None:
            try:
                if os.name == "nt":
                    try:
                        self.child.send_signal(signal.CTRL_BREAK_EVENT)
                    except OSError as exc:
                        # A headless runner may have no attached Windows console.
                        if exc.winerror != 6:
                            raise
                        before = self.err.stat().st_size
                        self.path.unlink(missing_ok=True)
                        self.wait_for(
                            lambda: (
                                b"Unavailable until edited"
                                in self.err.read_bytes()[before:]
                            )
                        )
                        return
                else:
                    self.child.send_signal(signal.SIGINT)
                self.assertEqual(self.child.wait(timeout=6), 0, self.err.read_text())
            finally:
                if self.child.poll() is None:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(self.child.pid)],
                            check=True,
                        )
                    else:
                        self.child.kill()
                    self.child.wait(timeout=5)

    def save(self, text):
        temporary = self.root / "edit.tmp"
        temporary.write_text(text, encoding="utf-8")
        if self.path.is_file():
            stamp = self.path.stat().st_mtime_ns
            os.utime(temporary, ns=(stamp, stamp))
        temporary.replace(self.path)

    def wait_for(self, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.child.poll() is None:
            if predicate():
                return
            time.sleep(0.02)
        self.fail(f"Worker did not reach expected state: {self.err.read_text()}")

    def request(self, *, write=False, timeout=5):
        conn = HTTPConnection(self.host, timeout=timeout)
        try:
            if write:
                conn.request(
                    "POST", "/write", "{}", {"Content-Type": "application/json"}
                )
            else:
                conn.request("GET", "/version")
            response = conn.getresponse()
            return response.status, response.read()
        except OSError:
            return None
        finally:
            conn.close()

    def unavailable(self, *, write=False):
        result = self.request(write=write, timeout=1)
        if os.name == "nt":
            return result is None
        return result is not None and result[0] == 503 and b"did not run" in result[1]

    @unittest.skipIf(os.name == "nt", "Unix listener handoff")
    def test_no_replay_during_import_or_failed_startup(self):
        slow = (
            APP.replace("N", "2")
            + """
event("waiting")
while not Path("allow-import").exists():
    time.sleep(0.01)
"""
        )
        self.save(slow)
        self.wait_for(lambda: "waiting" in self.events.read_text())
        self.assertTrue(self.unavailable(write=True))
        conn = HTTPConnection(self.host, timeout=2)
        try:
            conn.request("POST", "/write", "{}", {"Origin": "https://example.org"})
            response = conn.getresponse()
            self.assertEqual(response.status, 403)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(response.getheader("Connection"), "close")
            response.read()
        finally:
            conn.close()
        (self.root / "allow-import").touch()
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.assertNotIn("begin", self.events.read_text())

    @unittest.skipIf(os.name == "nt", "Unix listener handoff")
    def test_application_stdin_cannot_consume_supervisor_messages(self):
        self.save("import sys\nassert sys.stdin.read() == ''\n" + APP.replace("N", "2"))
        self.wait_for(lambda: self.request() == (200, b"2"))

    def test_same_size_save_then_syntax_failure_and_recovery(self):
        self.save(APP.replace("N", "2"))
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.save("def broken(:\n")
        self.wait_for(lambda: "app.py:1:" in self.err.read_text())
        self.assertTrue(self.unavailable())
        self.save(APP.replace("N", "3"))
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.stop()
        self.assertIsNone(self.request())
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["start 1", "stop 1", "start 2", "stop 2", "start 3", "stop 3"],
        )

    @unittest.skipIf(os.name == "nt", "Creating symlinks may require elevation")
    def test_path_replacement_never_switches_to_a_namesake(self):
        other = self.root / "other.py"
        other.write_text(APP.replace("N", "9"))
        self.path.unlink()
        self.path.symlink_to(other)
        self.wait_for(lambda: "without symlinks" in self.err.read_text())
        self.assertTrue(self.unavailable())
        self.save(APP.replace("N", "2"))
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.assertNotIn("start 9", self.events.read_text())

    def test_reload_drains_one_write_before_starting_the_next_worker(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.request, write=True)
            self.wait_for(lambda: "begin 1" in self.events.read_text())
            self.save(APP.replace("N", "2"))
            self.wait_for(lambda: "Unavailable during reload" in self.err.read_text())
            self.wait_for(self.unavailable)
            (self.root / "release").touch()
            self.assertEqual(pending.result(timeout=5), (200, b"1"))
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["start 1", "begin 1", "written 1", "stop 1", "start 2"],
        )

    def test_worker_startup_failure_waits_for_the_next_edit(self):
        self.save('raise RuntimeError("startup failed")\n')
        self.wait_for(lambda: "worker exited" in self.err.read_text())
        self.assertIn("startup failed", self.err.read_text())
        self.assertTrue(self.unavailable())
        self.save(APP.replace("N", "2"))
        self.wait_for(lambda: self.request() == (200, b"2"))

    def test_stuck_write_hits_deadline_and_is_not_replayed(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.request, write=True)
            self.wait_for(lambda: "begin 1" in self.events.read_text())
            self.save(APP.replace("N", "2"))
            self.wait_for(lambda: self.request() == (200, b"2"))
            self.assertIsNone(pending.result(timeout=5))
        self.assertIn("did not drain", self.err.read_text())
        self.assertEqual(
            self.events.read_text().splitlines(), ["start 1", "begin 1", "start 2"]
        )
