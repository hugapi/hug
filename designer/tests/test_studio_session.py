"""Native transport, local history and real saves through the installed editor."""

import importlib.util
import io
import socket
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch
from urllib.parse import urlsplit

from hug_studio.session import Draft, Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    HUG,
    NAME,
    SCRIPTS,
    SUFFIX,
    TRIPWIRE,
    Project,
    protocol_args,
    source_argument,
)

BINARY = SCRIPTS / f"hug-studio{SUFFIX}"


class History(unittest.TestCase):
    def test_edit_snapshots_and_grouping(self):
        saved = {"fields": {"weight": {"label": "Mass"}}}
        draft = Draft({"revision": "original", "overrides": saved})
        edit = draft.overrides
        edit["fields"]["weight"]["label"] = "K"
        draft.set(edit, "label")
        edit["fields"]["weight"]["label"] = "Kg"
        draft.set(edit, "label")
        draft.end_group()
        edit["fields"]["weight"]["label"] = "Kilograms"
        draft.set(edit, "label")
        edit.clear()
        self.assertTrue(draft.dirty)
        self.assertEqual(draft.overrides["fields"]["weight"]["label"], "Kilograms")
        self.assertEqual(draft.opened["overrides"], saved)
        draft.undo()
        self.assertEqual(draft.overrides["fields"]["weight"]["label"], "Kg")
        draft.undo()
        self.assertFalse(draft.can_undo)
        self.assertFalse(draft.dirty)
        draft.redo()
        draft.set(draft.overrides)
        self.assertTrue(draft.can_redo)
        draft.reset()
        self.assertEqual(draft.overrides, {})
        self.assertTrue(draft.dirty)
        self.assertFalse(draft.can_redo)
        draft.undo()
        self.assertEqual(draft.overrides["fields"]["weight"]["label"], "Kg")

    def test_bounded_history_and_empty_operations(self):
        draft = Draft({})
        draft.undo()
        draft.redo()
        draft.reset()
        self.assertFalse(draft.dirty)
        self.assertFalse(draft.can_undo)
        for i in range(160):
            draft.set({"button": str(i)})
        for _ in range(150):
            draft.undo()
        self.assertFalse(draft.can_undo)
        self.assertEqual(draft.overrides, {"button": "9"})


class Transport(unittest.TestCase):
    def test_one_utf8_line_per_request_and_clean_eof(self):
        args = ["--source", "rates & fees.py"]
        with patch("subprocess.Popen") as spawn:
            child = spawn.return_value
            child.stdin = io.BytesIO()
            child.stdout = io.BytesIO(
                b'{"ok":false,"error":"Check the heading."}\n'
                b'{"ok":true,"result":{"label":"Caf\xc3\xa9"}}\n'
            )
            with Session(BINARY, args) as session:
                spawn.assert_called_once_with(
                    [str(BINARY), "--studio-pipe", *args],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                with self.assertRaisesRegex(StudioError, "Check the heading"):
                    session.request("preview", title="Café\nTea")
                self.assertEqual(session.request("project"), {"label": "Café"})
                self.assertEqual(
                    child.stdin.getvalue(),
                    b'{"op":"preview","title":"Caf\xc3\xa9\\nTea"}\n{"op":"project"}\n',
                )
            session.close()
            self.assertTrue(child.stdin.closed)
            self.assertTrue(child.stdout.closed)
            child.wait.assert_called_once()
            with self.assertRaisesRegex(StudioError, "closed"):
                session.request("project")

    def test_rejected_requests_leave_the_pipe_untouched(self):
        with patch("subprocess.Popen") as spawn:
            child = spawn.return_value
            child.stdin = io.BytesIO()
            child.stdout = io.BytesIO(b'{"ok":true,"result":{}}\n')
            with Session(BINARY, []) as session:
                for value in ({"bad"}, float("nan"), "\udcff", "é" * 131072):
                    with self.assertRaises(StudioError):
                        session.request("preview", title=value)
                self.assertEqual(child.stdin.getvalue(), b"")
                body = "a" * (256 * 1024 - len(b'{"op":"preview","title":""}'))
                session.request("preview", title=body)
                self.assertEqual(len(child.stdin.getvalue()), 256 * 1024 + 1)

    def test_partial_or_malformed_replies_are_terminal(self):
        for line in (
            b"",
            b"private raw output\n",
            b"\xff\n",
            b'{"ok":true,"result":{}}',
            b'{"ok":1,"result":{}}\n',
            b'{"ok":true,"result":[]}\n',
            b'{"ok":false}\n',
        ):
            with self.subTest(line=line), patch("subprocess.Popen") as spawn:
                child = spawn.return_value
                child.stdout = io.BytesIO(line)
                with Session(BINARY, []) as session:
                    with self.assertRaisesRegex(
                        StudioError, "check the files"
                    ) as error:
                        session.request("save")
                    self.assertNotIn("private", str(error.exception))
                    with self.assertRaisesRegex(StudioError, "closed"):
                        session.request("save")
                child.stdin.write.assert_called_once()

    def test_broken_pipe_reaps_a_stalled_child_without_retry(self):
        with patch("subprocess.Popen") as spawn:
            child = spawn.return_value
            child.stdin.flush.side_effect = BrokenPipeError("private details")
            child.wait.side_effect = [subprocess.TimeoutExpired("editor", 5), 0]
            with (
                Session(BINARY, []) as session,
                self.assertRaisesRegex(StudioError, "check the files"),
            ):
                session.request("save")
            child.stdin.write.assert_called_once()
            child.kill.assert_called_once()
            self.assertEqual(child.wait.call_count, 2)

    def test_interrupt_stalled_read_seals_session_and_reaps_real_child(self):
        # The fixture never answers or looks at stdin. Even graceful EOF
        # cannot wake it. A watchdog bounds the test if a lock regresses.
        with (
            subprocess.Popen(
                [sys.executable, "-IB", "-c", "import time; time.sleep(8)"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as child,
            patch("subprocess.Popen", return_value=child),
        ):
            session = Session(BINARY, [])
            reading = Event()
            readline = child.stdout.readline

            def read():
                reading.set()
                return readline()

            with (
                patch.object(child.stdout, "readline", read),
                ThreadPoolExecutor(2) as pool,
            ):
                first = pool.submit(session.request, "project")
                self.assertTrue(reading.wait(2))
                queued = pool.submit(session.request, "rescan")
                self.assertFalse(session.interrupt())
                self.assertIsNotNone(child.poll())
                with self.assertRaisesRegex(StudioError, "Lost contact"):
                    first.result(timeout=2)
                with self.assertRaisesRegex(StudioError, "closed"):
                    queued.result(timeout=2)
            self.assertTrue(child.stdin.closed)
            self.assertTrue(child.stdout.closed)
            self.assertFalse(session.interrupt())
            session.close()

    def test_interrupt_cannot_wait_on_the_writer_or_unbounded_reap(self):
        for operation in ("preview", "interfacetest", "libraryinspect"):
            with self.subTest(operation=operation):
                self.check_writer(operation)

    def check_writer(self, operation):
        writing = Event()
        release = Event()

        def write(_message):
            writing.set()
            if release.wait(3):
                raise BrokenPipeError
            raise AssertionError("Interrupt waited for the stalled writer.")

        with patch("subprocess.Popen") as spawn, ThreadPoolExecutor(1) as pool:
            child = spawn.return_value
            child.stdin.write.side_effect = write
            child.wait.side_effect = subprocess.TimeoutExpired("editor", 1)
            session = Session(BINARY, [])
            request = pool.submit(session.request, operation, trust=True)
            try:
                self.assertTrue(writing.wait(2))
                self.assertFalse(session.interrupt())
                child.stdin.close.assert_not_called()
                child.kill.assert_called_once()
                self.assertEqual(child.wait.call_count, 2)
                for call in child.wait.call_args_list:
                    self.assertGreater(call.kwargs["timeout"], 0)
            finally:
                release.set()
            with self.assertRaisesRegex(StudioError, "Lost contact"):
                request.result(timeout=2)
            child.stdin.write.assert_called_once()
            child.stdin.close.assert_called_once()
            child.stdout.close.assert_called_once()

    def test_trusted_run_in_progress_gets_a_chance_to_stop_before_kill(self):
        for operation in (
            "run",
            "libraryrun",
            "adaptive_run",
            "project_browser_start",
            "exampletest",
            "interfacetest",
            "libraryinspect",
        ):
            with self.subTest(operation=operation):
                self.check_interrupt(operation)

    def check_interrupt(self, operation):
        reading = Event()
        stopped = Event()

        def read():
            reading.set()
            if stopped.wait(4):
                return b'{"ok":true,"result":{"running":true}}\n'
            raise AssertionError("Interrupt did not signal EOF.")

        with patch("subprocess.Popen") as spawn, ThreadPoolExecutor(1) as pool:
            child = spawn.return_value
            child.stdout.readline.side_effect = read
            child.stdin.close.side_effect = stopped.set
            child.wait.return_value = 0
            session = Session(BINARY, [])
            options = {"adapter": "browser"} if operation == "interfacetest" else {}
            request = pool.submit(session.request, operation, trust=True, **options)
            self.assertTrue(reading.wait(2))
            self.assertTrue(session.interrupt())
            with self.assertRaisesRegex(StudioError, "Lost contact"):
                request.result(timeout=2)
            child.wait.assert_called_once()
            self.assertGreater(
                child.wait.call_args.kwargs["timeout"],
                {"exampletest": 13, "libraryinspect": 18, "interfacetest": 83}.get(
                    operation, 11
                ),
            )
            child.kill.assert_not_called()
            self.assertTrue(session.interrupt())

    def test_launch_errors_do_not_contain_paths(self):
        with patch("subprocess.Popen", side_effect=OSError("private path")) as spawn:
            for binary in (Path("hug-studio"), BINARY):
                with self.assertRaises(StudioError) as error:
                    Session(binary, [])
                self.assertNotIn("private", str(error.exception))
            spawn.assert_called_once()


class Installed(Project):
    def connect(self):
        return Session(
            BINARY,
            [
                "--source",
                source_argument(self.source),
                "--hug",
                str(HUG),
                *protocol_args(),
            ],
        )

    def test_interrupt_stops_the_trusted_application(self):
        self.check_interrupt("web")

    @unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
    def test_interrupt_stops_the_flutter_application(self):
        self.check_interrupt("flutter_web")

    def check_interrupt(self, surface):
        self.assertEqual(self.source.read_bytes(), self.original)
        with self.connect() as session:
            choice = {
                "target": 0,
                "revision": session.request("open", target=0)["revision"],
            }
            review = session.request("runreview", surface=surface, **choice)
            running = session.request(
                "run", trust=True, approval=review["approval"], **choice
            )
            address = urlsplit(running["url"])
            self.assertEqual(address.hostname, "127.0.0.1")
            self.assertTrue(session.interrupt())
            with self.assertRaisesRegex(StudioError, "closed"):
                session.request("runstatus")
        with (
            self.assertRaises(OSError),
            socket.create_connection((address.hostname, address.port), timeout=1),
        ):
            self.fail("Trusted app still accepts connections after EOF.")

    def test_function_denial_review_save_and_reopen(self):
        source = TRIPWIRE.replace(b"Path(", b"Path(__file__).with_name(")
        self.source.write_bytes(source)
        with self.connect() as session:
            self.assertEqual(session.request("project")["targets"][0]["name"], NAME)
            draft = Draft(session.request("open", target=0))
            target = {"target": 0, "revision": draft.opened["revision"]}
            with self.assertRaises(StudioError):
                session.request(
                    "review",
                    overrides={"fields": {"_actor": {"label": "Who"}}},
                    **target,
                )
            draft.set({"button": "Estimer le coût"})
            payload = dict(target, overrides=draft.overrides)
            review = session.request("review", **payload)
            self.assertIn("Estimer le coût", review["diff"])
            with self.assertRaises(StudioError):
                session.request(
                    "save",
                    **target,
                    overrides={"button": "Other"},
                    digest=review["digest"],
                )
            self.assertFalse(self.settings.exists())
            saved = session.request("save", **payload, digest=review["digest"])
            self.assertEqual(saved["overrides"], draft.overrides)
        with self.connect() as session:
            self.assertEqual(
                session.request("open", target=0)["overrides"], draft.overrides
            )
        self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [self.settings, self.source])

    def test_layout_reset_and_stale_save(self):
        source = b'import hug\n\n@hug.page("/")\ndef desk():\n    return hug.column(hug.heading("Desk"))\n'
        self.source.write_bytes(source)
        with self.connect() as session:
            draft = Draft(session.request("open", target=0))
            draft.set({"edits": [{"op": "text", "path": [0], "value": "Returns"}]})
            draft.reset()
            self.assertEqual(draft.overrides, {"edits": []})
            self.assertFalse(draft.dirty)
            draft.undo()
            payload = {
                "target": 0,
                "revision": draft.opened["revision"],
                **draft.overrides,
            }
            review = session.request("layout", mode="review", **payload)
            self.assertIn("Returns", review["diff"])
            self.assertNotIn("html", review)
            external = b"# Kept by the author\n" + source
            self.source.write_bytes(external)
            with self.assertRaisesRegex(StudioError, "changed"):
                session.request(
                    "layout", mode="save", digest=review["digest"], **payload
                )
            self.assertNotEqual(
                session.request("open", target=0)["revision"], payload["revision"]
            )
            self.assertEqual(self.source.read_bytes(), external)


if __name__ == "__main__":
    unittest.main()
