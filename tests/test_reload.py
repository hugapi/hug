"""Exercise dev reload across real process and loopback boundaries."""

import json
import os
import py_compile
import shutil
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

APP = """import atexit, os, time, hug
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
def write(ticket: str = "pending"):
    event("begin N")
    while not Path("release").exists():
        time.sleep(0.01)
    with Path("writes").open("a") as log:
        print(ticket, N, file=log)
        log.flush()
        os.fsync(log.fileno())
    event("written N")
    return N
"""


class ReloadSession(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hug dev ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "app.py"
        self.out = self.root / "out"
        self.err = self.root / "err"
        self.events = self.root / "events"
        self.save(APP.replace("N", "1"))

    def launch(self):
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

    def connect(self):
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
        self.replace(self.path, text)

    def replace(self, path, text):
        temporary = path.with_name("edit.tmp")
        temporary.write_text(text, encoding="utf-8")
        if not path.is_symlink() and path.is_file():
            stamp = path.stat().st_mtime_ns
            os.utime(temporary, ns=(stamp, stamp))
        # Windows can briefly deny a rename while another process reads the
        # file. Retry only that same atomic edit and keep its original mtime.
        for attempt in range(6):
            try:
                temporary.replace(path)
                return
            except PermissionError as error:
                if os.name != "nt" or error.winerror not in (5, 32) or attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))

    def wait_for(self, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.child.poll() is None:
            if predicate():
                return
            time.sleep(0.02)
        self.fail(f"Worker did not reach expected state: {self.err.read_text()}")

    def request(self, *, write=False, timeout=5, ticket=None):
        conn = HTTPConnection(self.host, timeout=timeout)
        try:
            if write or ticket is not None:
                payload = {} if ticket is None else {"ticket": ticket}
                conn.request(
                    "POST",
                    "/write",
                    json.dumps(payload),
                    {"Content-Type": "application/json"},
                )
            else:
                conn.request("GET", "/version")
            response = conn.getresponse()
            return response.status, response.read()
        except OSError:
            return None
        finally:
            conn.close()

    def unavailable(self, *, write=False, timeout=1):
        result = self.request(write=write, timeout=timeout)
        if os.name == "nt":
            return result is None
        return result is not None and result[0] == 503 and b"did not run" in result[1]


class InventoryReload(ReloadSession):
    def test_mounted_group_sibling_edit_denial_failure_and_recovery(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "inventory"
        shutil.copyfile(example / "app.py", self.path)
        package = self.root / "inventory"
        package.mkdir()
        for source in (example / "inventory").glob("*.py"):
            shutil.copyfile(source, package / source.name)
        sibling = package / "items.py"
        original = sibling.read_text()
        self.launch()
        self.wait_for(lambda: self.out.read_text().startswith("http://127.0.0.1:"))
        self.host = urlsplit(self.out.read_text().splitlines()[0]).netloc

        def read(token):
            conn = HTTPConnection(self.host, timeout=3)
            try:
                conn.request(
                    "GET", "/items/7", headers={"Authorization": f"Bearer {token}"}
                )
                response = conn.getresponse()
                return response.status, response.read()
            except OSError:
                return None, b""
            finally:
                conn.close()

        status, body = read("demo")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body), {"detail": "Unknown item"})
        self.assertEqual(read("next")[0], 403)
        # Change only the provider in a transitive import, preserving size and mtime.
        self.replace(sibling, original.replace("Bearer demo", "Bearer next"))
        self.wait_for(lambda: read("next")[0] == 404)
        self.assertEqual(read("demo")[0], 403)
        self.replace(sibling, original + '\nitems.get("/{sku}")(read)\n')
        self.wait_for(lambda: "Unavailable until edited" in self.err.read_text())
        self.assertTrue(self.unavailable())
        self.replace(sibling, original)
        self.wait_for(lambda: read("demo")[0] == 404)
        self.assertEqual(read("next")[0], 403)


class PendingSaveTests(ReloadSession):
    def test_pending_save_blocks_first_import_until_recovery(self):
        marker = self.root / (".guibuilder-" + "a" * 32 + ".recovery")
        marker.mkdir()
        self.launch()
        self.wait_for(lambda: "Pending hug studio save" in self.err.read_text())
        self.assertIn(marker.name, self.err.read_text())
        self.assertFalse(self.events.exists())
        self.assertFalse(self.out.read_bytes())
        marker.rmdir()
        self.connect()
        self.assertEqual(self.events.read_text().splitlines(), ["start 1"])


class ReloadTests(ReloadSession):
    def setUp(self):
        super().setUp()
        self.launch()
        self.connect()

    def test_grouped_save_defers_reload_without_importing_partial_changes(self):
        marker = self.root / (".guibuilder-" + "ab34" * 8 + ".recovery")
        marker.mkdir()
        self.save(APP.replace("N", "2"))
        self.wait_for(lambda: "Pending hug studio save" in self.err.read_text())
        self.assertTrue(self.unavailable(write=True))
        self.save(APP.replace("N", "3"))
        # A staged edit cannot wake a worker while recovery is pending.
        time.sleep(0.65)
        self.assertTrue(self.unavailable())
        self.assertEqual(self.err.read_text().count("Pending hug studio save"), 1)
        marker.rmdir()
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.assertEqual(
            self.events.read_text().splitlines(), ["start 1", "stop 1", "start 3"]
        )

    def test_interrupted_single_file_save_waits_for_manual_recovery(self):
        marker = self.root / (".guibuilder-" + "F0" * 16 + ".tmp")
        marker.write_bytes(b"private unfinished data")
        self.save(APP.replace("N", "2"))
        self.wait_for(lambda: "Pending hug studio save" in self.err.read_text())
        self.assertTrue(self.unavailable(write=True))
        self.assertEqual(marker.read_bytes(), b"private unfinished data")
        self.assertNotIn("private unfinished data", self.err.read_text())
        self.assertNotIn("start 2", self.events.read_text())
        marker.rename(self.root / "reviewed.tmp")
        self.wait_for(lambda: self.request() == (200, b"2"))

    def test_only_exact_recovery_markers_hold_reload(self):
        for name in ("a" * 31, "g" * 32, "a" * 33):
            (self.root / f".guibuilder-{name}.recovery").mkdir()
            (self.root / f".guibuilder-{name}.tmp").touch()
        (self.root / (".guibuilder-" + "b" * 32 + ".tmp")).mkdir()
        (self.root / (".guibuilder-" + "a" * 32 + ".recovery")).touch()
        self.save(APP.replace("N", "2"))
        self.wait_for(lambda: self.request() == (200, b"2"))

    def test_save_started_during_import_prevents_handoff(self):
        self.save(
            APP.replace("N", "2")
            + '\nwhile not Path("continue").exists(): time.sleep(0.01)\n'
        )
        self.wait_for(lambda: "start 2" in self.events.read_text())
        marker = self.root / (".guibuilder-" + "F" * 32 + ".recovery")
        marker.mkdir()
        (self.root / "continue").touch()
        self.wait_for(lambda: "Pending hug studio save" in self.err.read_text())
        self.assertEqual(len(self.out.read_text().splitlines()), 1)
        self.assertTrue(self.unavailable())
        self.save(APP.replace("N", "3"))
        marker.rmdir()
        self.wait_for(lambda: self.request() == (200, b"3"))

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
        if os.name == "nt":
            self.assertTrue(self.unavailable(write=True))
        else:
            status, body = self.request()
            self.assertEqual(status, 503)
            self.assertIn(b"Refresh after startup", body)
            self.assertIn(b"terminal running hug dev", body)
            self.assertEqual(
                self.request(write=True),
                (503, b"Hug is unavailable during reload. This request did not run."),
            )
            self.reject_foreign_origin()
        (self.root / "allow-import").touch()
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.assertNotIn("begin", self.events.read_text())

    def reject_foreign_origin(self):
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

    def test_second_save_during_import_never_activates_stale_writer(self):
        self.save(
            APP.replace("N", "2")
            + '\nwhile not Path("continue").exists(): time.sleep(0.01)\n'
        )
        self.wait_for(lambda: "start 2" in self.events.read_text())
        self.assertTrue(self.unavailable(write=True, timeout=0.3))
        self.save(APP.replace("N", "3"))
        (self.root / "continue").touch()
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.assertEqual(
            self.out.read_text().splitlines(), [f"http://{self.host}/"] * 2
        )
        (self.root / "release").touch()
        self.assertEqual(self.request(ticket="fresh"), (200, b"3"))
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["fresh 3"])
        self.assertNotIn("begin 2", self.events.read_text())

    def test_missing_port_during_import_never_starts_an_unsupervised_server(self):
        self.save(APP.replace("N", "2") + '\nos.environ.pop("HUG_INTERNAL_PORT")\n')
        self.wait_for(lambda: "worker exited" in self.err.read_text())
        self.assertTrue(self.unavailable(write=True))
        self.assertEqual(len(self.out.read_text().splitlines()), 1)
        self.save(APP.replace("N", "3"))
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.assertNotIn("begin", self.events.read_text())
        self.assertFalse((self.root / "writes").exists())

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

    def import_rate(self):
        rate = self.root / "tariff.py"
        self.replace(rate, "rate = 2\n")
        self.replace(self.root / "helper.py", "import tariff\nrate = tariff.rate\n")
        self.save("from helper import rate\n" + APP.replace("N", "rate"))
        self.wait_for(lambda: self.request() == (200, b"2"))
        return rate

    def test_transitive_import_atomic_edit_failure_and_recovery(self):
        rate = self.import_rate()
        py_compile.compile(
            str(rate),
            doraise=True,
            invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
        )
        # Preserve even the nanosecond mtime. No edit touches the entry file
        # or the intermediate import after the first successful request.
        self.replace(rate, "rate = 3\n")
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.replace(rate, "rate = (\n")
        self.wait_for(lambda: "Unavailable until edited" in self.err.read_text())
        self.assertTrue(self.unavailable())
        self.replace(rate, "rate = 4\n")
        self.wait_for(lambda: self.request() == (200, b"4"))
        before = self.err.stat().st_size
        rate.unlink()
        self.wait_for(
            lambda: b"Unavailable until edited" in self.err.read_bytes()[before:]
        )
        self.assertTrue(self.unavailable())
        self.replace(rate, "rate = 5\n")
        self.wait_for(lambda: self.request() == (200, b"5"))

    def test_package_relative_imports_and_initializer(self):
        package = self.root / "prices"
        package.mkdir()
        init = package / "__init__.py"
        self.replace(init, "from .quotes import rate\n")
        self.replace(package / "quotes.py", "from .rates import domestic as rate\n")
        rate = package / "rates.py"
        self.replace(rate, "domestic = 2\n")
        self.save("from prices import rate\n" + APP.replace("N", "rate"))
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.replace(rate, "domestic = 3\n")
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.replace(init, "from .quotes import rate\nrate += 1\n")
        self.wait_for(lambda: self.request() == (200, b"4"))

    def test_unrelated_python_file_does_not_restart_worker(self):
        notes = self.root / "notes.py"
        self.replace(notes, "unrelated = 1\n")
        rate = self.import_rate()
        before = self.events.read_text()
        self.replace(notes, "unrelated = (\n")
        # Observe several 40 ms supervisor polls, then prove that a real
        # dependency change still reaches this same browser address.
        time.sleep(0.4)
        self.assertEqual(self.request(), (200, b"2"))
        self.assertEqual(self.events.read_text(), before)
        self.replace(rate, "rate = 3\n")
        self.wait_for(lambda: self.request() == (200, b"3"))

    @unittest.skipIf(os.name == "nt", "Creating symlinks may require elevation")
    def test_dependency_symlink_replacement_stays_unavailable(self):
        rate = self.import_rate()
        other = Path(self.enterContext(tempfile.TemporaryDirectory())) / "external.py"
        other.write_text(
            'from pathlib import Path\nPath("wrong-module").touch()\nrate = 9\n'
        )
        link = self.root / "replacement"
        link.symlink_to(other)
        link.replace(rate)
        self.wait_for(lambda: "Unavailable until edited" in self.err.read_text())
        self.assertTrue(self.unavailable())
        self.replace(rate, "rate = 3\n")
        self.wait_for(lambda: self.request() == (200, b"3"))
        self.assertFalse((self.root / "wrong-module").exists())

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
            # Windows can retry a refused TCP connection for the entire
            # one-second HTTP drain budget. Leave time for the pending write.
            self.wait_for(
                lambda: self.unavailable(timeout=0.1 if os.name == "nt" else 1)
            )
            (self.root / "release").touch()
            self.assertEqual(pending.result(timeout=5), (200, b"1"))
        self.wait_for(lambda: self.request() == (200, b"2"))
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["start 1", "begin 1", "written 1", "stop 1", "start 2"],
        )
        self.assertEqual(self.request(ticket="next"), (200, b"2"))
        self.assertEqual(
            (self.root / "writes").read_text().splitlines(), ["pending 1", "next 2"]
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
        self.assertFalse((self.root / "writes").exists())
        self.assertEqual(
            self.events.read_text().splitlines(), ["start 1", "begin 1", "start 2"]
        )
