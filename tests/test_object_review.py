import collections
import functools
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from hug._objects import (
    ObjectSession,
    OneTimeRequired,
    SensitiveInput,
    StaleSource,
    _consequential,
)

from object_catalog import fixtures


def setUpModule():
    fixtures(
        __name__,
        "collect",
        "login",
        "Account",
        "callback",
        "Callback",
        "Child",
        "Items",
    )


def collect(*passwords):
    raise AssertionError


def authenticate(user, api_key):
    raise AssertionError


login = functools.partial(authenticate, "someone")


class Account:
    def __new__(cls, password):
        raise AssertionError


class Callback:
    def __call__(self, secret):
        raise AssertionError


callback = Callback()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.session = ObjectSession()

    def test_sensitive_positions(self):
        for name in ("collect", "login", "Account", "callback"):
            with self.subTest(name=name), self.assertRaises(SensitiveInput):
                self.session.call(__name__, name, ["hidden"], {}, approval="once")
        self.assertEqual(self.session.source(), "")

    def test_embedded_credentials(self):
        for value in (
            {"headers": {"Authorization": "hidden"}},
            [{"X-API-Key": "hidden"}],
            '{"password": "hidden"}',
            b"Bearer hidden",
            "https://name:hidden@example.org/",
            "https://example.org/?access_token=hidden",
            {"token=hidden": 3},
        ):
            with self.subTest(value=value), self.assertRaises(SensitiveInput):
                self.session.call("builtins", "str", [value], {}, approval="once")
        self.assertEqual(self.session.source(), "")

    def test_stale_source_after_one_time_approval(self):
        s = self.session
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "sample.py")
            path.write_text("# old")
            with patch.object(sys.modules[__name__], "__file__", str(path)):
                token = s.call(__name__, "Callback", [], {}, approval="once")
                path.write_text("# changed")
                s.revoke()
                for approval in ("session", "once"):
                    with self.assertRaises(StaleSource):
                        s.call("builtins", "list", [], {}, approval=approval)
                with self.assertRaises(StaleSource):
                    s.source()
                self.assertIsInstance(s.value(token), Callback)
                s.release(token)
                s.reset()
                self.assertEqual(s.history(), [])

    def test_review_effects_before_repeating(self):
        s = self.session
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "output.txt")
            token = s.call(
                "pathlib", "Path", [str(path)], {}, approval="once", label="output"
            )
            for approval in ("session", None):
                with self.assertRaises(OneTimeRequired):
                    s.invoke(token, "write_text", ["new"], {}, approval=approval)
            self.assertFalse(path.exists())
            s.invoke(token, "write_text", ["new"], {}, approval="once")
            self.assertEqual(path.read_text(), "new")
            path.write_text("preserve")
            s.release(token)
            self.assertEqual(
                s.history(),
                [
                    {
                        "label": "output",
                        "callable": "pathlib.Path",
                        "replay": "unknown",
                        "status": "completed",
                    },
                    {
                        "label": "result_2",
                        "callable": "output.write_text",
                        "replay": "consequential",
                        "status": "completed",
                    },
                ],
            )
            source = s.source()
            run = subprocess.run(
                [sys.executable, "-I", "-c", source], check=False, capture_output=True
            )
            self.assertIn(b"Stopped before output.write_text", run.stderr)
            self.assertEqual(path.read_text(), "preserve")
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    source.replace("raise _builtins.", "# raise _builtins."),
                ],
                check=True,
            )
            self.assertEqual(path.read_text(), "new")

    def test_process_and_script_calls_need_fresh_approval(self):
        for module, names in (
            (
                "os",
                "spawnv spawnlpe posix_spawn posix_spawnp execv execle fork forkpty",
            ),
            ("posix", "execve posix_spawn fork"),
            ("nt", "startfile spawnve"),
            ("runpy", "run_path run_module"),
            ("pty", "spawn"),
            ("asyncio", "create_subprocess_exec create_subprocess_shell"),
            ("asyncio.subprocess", "create_subprocess_shell"),
            ("multiprocessing", "Process Pool"),
            ("concurrent.futures", "ProcessPoolExecutor"),
            ("concurrent.futures.process", "ProcessPoolExecutor"),
            ("os", "killpg"),
            ("posix", "kill killpg replace chdir putenv"),
            ("nt", "kill replace chdir putenv"),
            ("cProfile", "runctx"),
            ("profile", "runctx"),
        ):
            for name in names.split():
                with self.subTest(module=module, name=name):
                    self.assertTrue(_consequential(module, name, None))
        self.assertFalse(_consequential("os.path", "split", None))

    def test_process_factory_and_receiver_do_not_grant_session_approval(self):
        import multiprocessing

        # Construct a dormant process only. The action must stop before dispatch.
        process = multiprocessing.Process()
        self.assertTrue(_consequential(None, "start", process))
        self.assertFalse(_consequential(None, "start", "ordinary value"))
        with patch("pty.spawn") as spawn:
            with self.assertRaises(OneTimeRequired):
                self.session.call("pty", "spawn", [["fixture"]], {}, approval="session")
            spawn.assert_not_called()
        self.assertEqual(self.session.history(), [])

    def test_script_replay_stops_before_loading_file(self):
        s = self.session
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "example.py")
            script.write_text("answer = 42\n")
            args = [str(script)]
            with self.assertRaises(OneTimeRequired):
                s.call("runpy", "run_path", args, {}, approval="session")
            self.assertEqual(s.history(), [])
            token = s.call("runpy", "run_path", args, {}, approval="once")
            self.assertEqual(s.value(token)["answer"], 42)
            with self.assertRaises(OneTimeRequired):
                s.call("runpy", "run_path", args, {})
            self.assertEqual(s.history()[0]["replay"], "consequential")
            script.unlink()
            run = subprocess.run(
                [sys.executable, "-I", "-c", s.source()],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("Stopped before runpy.run_path", run.stderr)

    def test_known_writers(self):
        for module, names in (
            ("tempfile", "mkdtemp mkstemp NamedTemporaryFile"),
            ("os", "symlink link"),
            ("numpy", "savez savez_compressed"),
            (
                None,
                "extractall symlink_to hardlink_to to_xml to_stata to_hdf to_clipboard",
            ),
        ):
            for name in names.split():
                with self.subTest(name=name):
                    self.assertTrue(_consequential(module, name, None))

    def test_symlink_requires_one_time_and_stops_in_recovered_script(self):
        s = self.session
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder, "link")
            token = s.call("pathlib", "Path", [str(link)], {}, approval="session")
            for approval in ("session", None):
                with self.assertRaises(OneTimeRequired):
                    s.invoke(token, "symlink_to", ["target"], {}, approval=approval)
            self.assertFalse(link.is_symlink())
            s.invoke(token, "symlink_to", ["target"], {}, approval="once")
            self.assertTrue(link.is_symlink())
            with self.assertRaisesRegex(RuntimeError, "FileExistsError"):
                s.invoke(token, "symlink_to", ["target"], {}, approval="once")
            link.unlink()
            self.assertEqual(s.history()[1]["replay"], "consequential")
            source = s.source(prefix=True)
            run = subprocess.run(
                [sys.executable, "-I", "-c", source], capture_output=True, check=False
            )
            self.assertIn(b"Stopped before result_1.symlink_to", run.stderr)
            self.assertFalse(link.is_symlink())

    def test_failed_step_history_does_not_expose_values(self):
        s = self.session
        with self.assertRaises(RuntimeError):
            s.call("builtins", "int", ["unlisted"], {}, approval="once")
        self.assertEqual(s.history()[0]["status"], "failed")
        self.assertNotIn("unlisted", str(s.history()))
        self.assertEqual(s.source(), "")


def unexpected():
    raise AssertionError("annotation evaluated")


class SuggestionProbe:
    def __getattribute__(self, name):
        raise AssertionError("no dynamic lookup")

    @property
    def unsafe(self):
        raise AssertionError

    @staticmethod
    def copy(
        item: "SuggestionProbe", *, size: "list[int] | tuple[int, int]", password: str
    ):
        raise AssertionError

    def unknown(self, other: "unexpected()"):
        raise AssertionError


class Child(SuggestionProbe):
    pass


class SuggestionTests(unittest.TestCase):
    def test_static_suggestions(self):
        s = ObjectSession()
        probe = s.call(__name__, "Child", [], {}, approval="once")
        size = s.call("builtins", "list", [[1, 2]], {}, approval="once")
        self.assertEqual(s.suggestions(probe, "unsafe"), [])
        self.assertEqual(s.suggestions(probe, "unknown"), [])
        self.assertEqual(s.suggestions(size, "append"), [])
        self.assertEqual(
            s.suggestions(probe, "copy"),
            [
                {"parameter": "item", "type": "SuggestionProbe", "tokens": [probe]},
                {"parameter": "size", "type": "list | tuple", "tokens": [size]},
            ],
        )
        s.release(size)
        self.assertEqual(s.suggestions(probe, "copy")[1]["tokens"], [])

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_paste(self):
        s = ObjectSession()
        image = s.call("PIL.Image", "new", ["RGB", [12, 12]], {}, approval="once")
        other = s.invoke(image, "copy", [], {}, approval="once")
        hints = {
            item["parameter"]: item["tokens"] for item in s.suggestions(image, "paste")
        }
        self.assertEqual(hints["im"], [image, other])
        self.assertEqual(hints["mask"], [image, other])


class Items(collections.UserList):
    pass


class InheritedSourceTests(unittest.TestCase):
    def test_changed_base_before_first_invocation(self):
        s = ObjectSession()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "base.py")
            path.write_text("# original")
            with patch.object(collections, "__file__", str(path)):
                token = s.call(__name__, "Items", [], {}, approval="once")
                path.write_text("# replacement")
                with self.assertRaises(StaleSource):
                    s.invoke(token, "append", [1], {}, approval="once")
                self.assertEqual(s.value(token), [])
                self.assertIn("append", s.members(token))
                s.release(token)

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_save_is_deliberate_and_never_repeated(self):
        s = ObjectSession()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "small.png")
            image = s.call("PIL.Image", "new", ["RGB", [4, 4]], {}, approval="once")
            small = s.invoke(image, "resize", [[2, 2]], {}, approval="once")
            gray = s.invoke(small, "convert", ["L"], {}, approval="once")
            with self.assertRaises(OneTimeRequired):
                s.invoke(gray, "save", [str(path)], {}, approval="session")
            self.assertFalse(path.exists())
            s.invoke(gray, "save", [str(path)], {}, approval="once")
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))
            path.unlink()
            run = subprocess.run(
                [sys.executable, "-I", "-c", s.source()],
                capture_output=True,
                check=False,
            )
            self.assertIn(b"Stopped before result_3.save", run.stderr)
            self.assertFalse(path.exists())
