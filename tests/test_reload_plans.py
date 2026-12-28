"""Bound worker planning operations across real requests and a development save."""

import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from test_page_plans import APP
from test_reload import HUG, ReloadSession
from test_runtime import request, server_process

# The package initializer runs before the worker imports its entry module.
# Count that module's source opens inside Python, separately from the Rust watcher.
INSTRUMENT = """
import sys
from pathlib import Path
from hug import _native

def audit(event, args):
    if event == "open" and isinstance(args[0], str) and Path(args[0]).name == "board.py":
        with Path("log").open("a") as log:
            print("source", file=log)

sys.addaudithook(audit)

# Enable the existing native startup markers while keeping the actual dev supervisor.
dev = _native.dev
def measured(routes, assets, profile, proxy, site, open_browser, marker=None, pwa=None):
    return dev(routes, assets, _native.profiler(None), proxy, site, open_browser, marker, pwa)
_native.dev = measured
"""


class ReloadPlans(ReloadSession):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out, self.err = self.root / "stdout", self.root / "stderr"
        package = self.root / "desk"
        package.mkdir()
        (package / "__init__.py").write_text(INSTRUMENT)
        self.path = package / "board.py"
        self.save(APP)
        self.child = self.enterContext(
            server_process(
                [HUG, "dev", "desk/board.py"],
                cwd=self.root,
                output=self.out,
                errors=self.err,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
            )
        )
        self.expected = Counter()

    def expect_events(self, *additional):
        self.expected.update(additional)
        events = Counter((self.root / "log").read_text().splitlines())
        events.update(
            re.findall(
                r"hug profile startup (native_planning|router)=",
                self.err.read_text(errors="replace"),
            )
        )
        self.assertEqual(events, self.expected)

    def exercise(self, host, label, actor, *, cold):
        headers = {"Authorization": "test"} if actor == "Lin" else {}
        status, cookie, page = request(host, **headers)
        self.assertEqual(status, 200)
        self.assertIn(label, page)
        if cold:
            self.expected.update(["send signature", "recent signature", "compile"])
        self.expect_events("identify", "read")
        headers["Cookie"] = cookie.split(";")[0]
        form = {
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "_hug_form": "send",
        }
        self.assertEqual(request(host, form, **headers)[0], 400)
        self.expect_events("identify", "read")
        self.assertEqual(request(host, form | {"note": "hello"}, **headers)[0], 303)
        self.expect_events("identify", actor)
        status, _, page = request(host, **headers)
        self.assertEqual(status, 200)
        self.assertIn(actor, page)
        self.expect_events("identify", "read")
        status, _, fragment = request(host, **headers, **{"X-Hug-Table": "recent"})
        self.assertEqual(status, 200)
        self.assertIn(label, fragment)
        self.expect_events("identify", "read")

    def test_per_worker_and_per_request_operations(self):
        for generation, label in enumerate(("One", "Second"), 1):
            if generation == 2:
                self.save(APP.replace('"One"', '"Second"'))
            self.wait_for(
                lambda generation=generation: (
                    self.out.read_bytes().count(b"\n") >= generation
                )
            )
            host = urlsplit(self.out.read_text().splitlines()[generation - 1]).netloc
            if generation == 1:
                original = host
            else:
                self.assertEqual(host, original)
            self.expect_events("source", "native_planning", "router")
            actors = ("Ada", "Lin") if generation == 1 else ("Lin", "Ada")
            for index, actor in enumerate(actors):
                with self.subTest(generation=generation, actor=actor):
                    self.exercise(host, label, actor, cold=index == 0)
