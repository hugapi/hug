"""Observe slow page opening, explicit sign-in and cleanup on the Flutter pipe."""

import signal
import tempfile
import time
import unittest
from pathlib import Path

from flutter_client import client, native
from test_runtime import HUG, server_process

APP = """
import time
from pathlib import Path
import hug

def record(event):
    with Path("events").open("a") as log:
        print(event, file=log)

def hold():
    Path("entered").touch()
    until = time.monotonic() + 6
    while not Path("release").exists():
        if time.monotonic() > until:
            raise TimeoutError
        time.sleep(.01)
    record("drained")

@hug.lifespan
def resources():
    try:
        yield
    finally:
        record("cleanup")

def identify(request):
    record("provider")
    if not Path("entered").exists() and CASE not in ("factory","close-factory"):
        hold()
    if CASE in ("invalid","close-invalid"):
        raise PermissionError(request.authorization)
    return "actor-canary"

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    assert _actor == "actor-canary"
    record("factory")
    if CASE in ("factory","close-factory"):
        hold()
    return hug.heading("Private")

@hug.page("/review")
def review():
    record("public")
    hold()
    if CASE in ("invalid","close-invalid"):
        raise ValueError("private-canary")
    if CASE == "denied":
        raise PermissionError("permission-canary")
    return hug.heading("Review queue")
"""

PEER = """
import os
import time

assert 'TEST_PROJECT' not in os.environ
opened = send('open')
if opened.get('sign_in'):
    assert opened == {'sign_in': '/'}
    assert not (project / 'events').exists()
    if CASE == 'cancel':
        sys.exit(0)
    message = {'action': 'sign_in', 'authorization': 'Demo permission-canary'}
    if CASE.startswith('close'):
        print('hug:1 ' + json.dumps(message), flush=True)
        while not (project / 'entered').exists():
            time.sleep(.01)
        os.close(sys.stdin.fileno())
        (project / 'closing').touch()
        sys.exit(0)
    reply = send(**message)
    if CASE == 'invalid':
        assert reply == {'denied': True}
        sys.exit(0)
    assert reply['root']['text'] == 'Private'
    assert reply['access']
else:
    assert opened['root']['text'] == 'Review queue'
(project / 'opened').touch()
"""


@native
class DesktopOpen(unittest.TestCase):
    def exercise(self, case, *, public=False):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        selection = ["--page", "/review"] if public else ["--sign-in"]
        setup = f"CASE = {case!r}\n"
        (root / "app.py").write_text(setup + APP, encoding="utf-8")
        env = self.enterContext(
            client(setup + f"project = Path({str(root)!r})\n" + PEER)
        )
        env["TEST_PROJECT"] = str(root)
        out, err = root / "out", root / "err"
        with server_process(
            [HUG, "ui", *selection, "app.py"], env=env, cwd=root, output=out, errors=err
        ) as process:
            if case != "cancel":
                waiting = root / ("closing" if case.startswith("close") else "entered")
                deadline = time.monotonic() + 5
                while (
                    not waiting.exists()
                    and process.poll() is None
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.01)
                self.assertTrue(waiting.exists(), err.read_text())
                self.assertFalse((root / "opened").exists())
                if case == "interrupt":
                    process.send_signal(signal.SIGINT)
                else:
                    (root / "release").touch()
            code = process.wait(timeout=8)
        output = out.read_text() + err.read_text()
        self.assertNotIn("canary", output)
        self.assertNotIn("Traceback", output)
        self.assertNotIn("http://", output)
        expected = 0
        if case == "interrupt":
            expected = 130
        elif public and case in ("invalid", "denied"):
            expected = 2
        self.assertEqual(code, expected, output)
        self.assertEqual((root / "opened").exists(), case in ("allow", "factory"))
        events = (root / "events").read_text().splitlines()
        self.assertEqual(events[-1], "cleanup")
        return events[:-1]

    def test_public_start_drains_before_display_or_reporting_failure(self):
        for case in ("allow", "invalid", "denied"):
            with self.subTest(case=case):
                self.assertEqual(
                    self.exercise(case, public=True), ["public", "drained"]
                )

    def test_sign_in_checks_identity_before_and_after_the_factory(self):
        self.assertEqual(
            self.exercise("allow"), ["provider", "drained", "factory", "provider"]
        )
        self.assertEqual(
            self.exercise("factory"), ["provider", "factory", "drained", "provider"]
        )
        self.assertEqual(self.exercise("invalid"), ["provider", "drained"])

    def test_cancel_before_submission_never_identifies(self):
        self.assertEqual(self.exercise("cancel"), [])

    def test_close_during_sign_in_discards_reply_and_cleans_up(self):
        self.assertEqual(self.exercise("close"), ["provider", "drained"])
        self.assertEqual(self.exercise("close-invalid"), ["provider", "drained"])
        self.assertEqual(
            self.exercise("close-factory"), ["provider", "factory", "drained"]
        )

    def interrupt(self, *, public=False):
        # Background shells can ignore SIGINT, which survives exec even in
        # a new session. Model a launch from an interactive terminal.
        if signal.getsignal(signal.SIGINT) != signal.SIG_IGN:
            return self.exercise("interrupt", public=public)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        try:
            return self.exercise("interrupt", public=public)
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)

    def test_interrupt_during_opening_cleans_up(self):
        self.assertEqual(self.interrupt(public=True), ["public"])
        self.assertEqual(self.interrupt(), ["provider"])

    def test_interrupt_from_background_test_runner_restores_signal(self):
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGINT, previous)
        self.assertEqual(self.interrupt(public=True), ["public"])
        self.assertEqual(signal.getsignal(signal.SIGINT), signal.SIG_IGN)
