"""Registered forms recheck the browser identity without running a preview."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, request, server

APP = """
import hug
from pathlib import Path

def identify(request):
    with Path("reads").open("a") as log:
        print("identity", file=log)
    if request.authorization == "broken":
        raise RuntimeError("provider-canary")
    if request.authorization == "echo":
        return request.authorization
    if Path("revoked").exists() or request.authorization not in ("test a", "test b"):
        raise PermissionError
    return {"test a": "Ada", "test b": "Lin"}[request.authorization]

@hug.ui("/cost", provide={"_actor": identify}, title="Restricted cost")
def charge(units: int, *, _actor):
    if units == 99:
        raise PermissionError("handler-canary")
    with Path("writes").open("a") as log:
        print(_actor, units, file=log)
    return units * 4
"""


class FormIdentity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root.joinpath("app.py").write_text(APP)
        self.reads = self.root / "reads"
        self.writes = self.root / "writes"

    def test_check_without_acquisition(self):
        for args in (
            ("check", "--runtime", "app.py"),
            ("inspect", "--runtime", "app.py", "--json"),
        ):
            proc = subprocess.run(
                [HUG, *args],
                check=False,
                cwd=self.root,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, proc)
            self.assertNotIn(b"_actor", proc.stdout)
        self.assertFalse(self.reads.exists())
        self.assertFalse(self.writes.exists())

    def test_access_guidance_never_discloses_the_form_or_replays_a_submission(self):
        with server(self.root, "app.py", dev=True) as host:
            path = "/cost"
            status, header, form = request(host, path=path, Authorization="test a")
            self.assertEqual(status, 200)
            cookie = header.split(";")[0]
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', form)[1]
            fields = {"_hug_csrf": token, "units": "draft-canary"}
            for status, cookie_header, page in [
                request(host, path=path),
                request(host, fields, path=path, Cookie=cookie),
                request(host, fields, path=path, Cookie=cookie, Authorization="test b"),
            ]:
                self.assertEqual(status, 403)
                self.assertIsNone(cookie_header)
                self.assertIn("Access required", page)
                self.assertIn("ask the site owner", page)
                self.assertIn('href="/cost">Open a fresh form</a>', page)
                for hidden in (
                    "Restricted cost",
                    "Units",
                    "_actor",
                    "draft-canary",
                    "Ada",
                    "Lin",
                    cookie,
                    token,
                    "<form",
                    "<script",
                    "http-equiv",
                ):
                    self.assertNotIn(hidden, page)
            self.assertFalse(self.writes.exists())

    def test_session_rechecks_actor_before_validation_and_handler(self):
        log = self.root / "errors.log"
        with server(self.root, "app.py", dev=True, stderr_path=log) as host:

            def visit(auth, values=None, cookie=None):
                headers = {"Authorization": auth} if auth else {}
                if cookie:
                    headers["Cookie"] = cookie
                return request(host, values, path="/cost", **headers)

            def open_form(auth, cookie=None):
                status, header, html = visit(auth, cookie=cookie)
                self.assertEqual(status, 200)
                self.assertIn("Restricted cost", html)
                self.assertNotIn("_actor", html)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
                return header.split(";")[0], {"_hug_csrf": token, "units": 3}

            for auth, expected in [(None, 403), ("echo", 403), ("broken", 500)]:
                status, cookie, body = visit(auth)
                self.assertEqual(status, expected)
                self.assertIsNone(cookie)
                self.assertNotIn("Restricted cost", body)
                self.assertNotIn("canary", body)
            self.assertFalse(self.writes.exists())
            cookie, first = open_form("test a")
            before = self.reads.read_bytes()
            self.assertEqual(visit("test a", {"units": 3}, cookie)[0], 403)
            self.assertEqual(before, self.reads.read_bytes())
            self.assertEqual(visit("test a", dict(first, _actor="Lin"), cookie)[0], 400)
            self.assertFalse(self.writes.exists())
            self.assertEqual(visit("test a", first, cookie)[0], 200)
            self.assertEqual(self.writes.read_text(), "Ada 3\n")
            for auth in (None, "test b"):
                status, _, html = visit(
                    auth, dict(first, units="private-draft"), cookie
                )
                self.assertEqual(status, 403)
                self.assertNotIn("private-draft", html)
                self.assertNotIn("Restricted cost", html)
            self.assertEqual(visit("test b", first, cookie)[0], 403)
            cookie, second = open_form("test b", cookie)
            self.assertNotEqual(first["_hug_csrf"], second["_hug_csrf"])
            self.assertEqual(visit("test b", first, cookie)[0], 403)
            self.assertEqual(
                visit("test b", dict(second, units=99), cookie), (403, None, "")
            )
            self.assertEqual(visit("test b", second, cookie)[0], 200)
            (self.root / "revoked").touch()
            self.assertEqual(visit("test b", cookie=cookie)[0], 403)
            self.assertEqual(visit("test b", second, cookie)[0], 403)
            self.assertEqual(self.writes.read_text(), "Ada 3\nLin 3\n")
        self.assertNotIn("canary", log.read_text())
