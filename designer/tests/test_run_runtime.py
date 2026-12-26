"""Installed trusted-run checks. Only launch disposable, known fixture copies."""

import contextlib
import json
import os
import re
import socket
import sys
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    EXAMPLES,
    HUG,
    NAME,
    SCRIPTS,
    SUFFIX,
    Project,
    api,
    protocol_args,
    request,
    server,
    source_argument,
)

# Synthetic local effects let us distinguish import from rendering and post.
FORM = b"""import os
from pathlib import Path

Path("imported").touch()
if "GUIBUILDER_TEST_SECRET" in os.environ:
    Path("leaked").touch()

def calculate_shipping(weight: float):
    Path("called").touch()
    return weight * 1.25
"""
PAGE = b"""import hug
from pathlib import Path
from rates import calculate_shipping

Path("imported").touch()

@hug.page("/quotes")
def home():
    Path("opened").touch()
    return hug.column(hug.heading("Rates"), hug.form(calculate_shipping, button="Quote"))
"""


class TrustedRun(Project):
    def designer(self, name=NAME):
        return server(
            self.project,
            HUG,
            "design",
            f"file.py:{name}",
            "--no-open",
            python=sys.executable,
        )

    def review(self, url, kind="web", *, surface=None, page=False):
        revision = api(url, "open", target=0)["revision"]
        choice = {"target": 0, "revision": revision}
        review = api(url, "runreview", **choice, surface=surface)
        self.assertEqual(review["kind"], kind)
        self.assertEqual(review["file"], "file.py")
        self.assertEqual(review["target"], 0)
        self.assertEqual(review["route"], "/quotes" if page or kind == "dev" else None)
        self.assertNotIn("url", review)
        return {**choice, "approval": review["approval"], "trust": True}

    def start(self, url, proposal):
        result = api(url, "run", **proposal)
        self.assertNotIn("approval", result)
        self.assertTrue(result["running"])
        self.assertEqual(api(url, "runstatus"), result)
        app = urlsplit(result["url"])
        self.assertEqual((app.scheme, app.hostname), ("http", "127.0.0.1"))
        self.assertNotEqual(app.port, url.port)
        return result["id"], app

    def closed(self, app):
        with (
            self.assertRaises(OSError),
            socket.create_connection((app.hostname, app.port), timeout=1),
        ):
            self.fail("Trusted application still accepts connections.")

    def test_explicit_trust_needed_for_each_current_selection(self):
        self.source.write_bytes(FORM)
        with self.designer() as url:
            self.assertEqual(api(url, "runstatus"), {"running": False})
            choice = {"target": 0, "revision": api(url, "open", target=0)["revision"]}
            api(url, "runreview", status=400, **choice, surface="shell")
            api(url, "runreview", status=409, **choice, surface="dev")
            first = self.review(url)
            api(url, "run", status=400, **first, argv=["--help"])
            api(url, "run", status=409, **{**first, "trust": False})
            api(url, "run", status=409, **first)
            for changed in (
                {"revision": "older"},
                {"approval": "invalid"},
                {"target": 1},
            ):
                api(url, "run", status=409, **(self.review(url) | changed))
            older = self.review(url)
            self.review(url)
            api(url, "run", status=409, **older)
            proposal = self.review(url)
            self.source.write_bytes(FORM + b"\n# external change\n")
            api(url, "run", status=409, **proposal)
            proposal = self.review(url)
            self.settings.write_text('[calculate_shipping]\nbutton = "Commit"\n')
            api(url, "run", status=409, **proposal)
            self.assertEqual(api(url, "runstatus"), {"running": False})
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_registered_identity_requires_approval_and_opens_only_its_route(self):
        self.source.write_text("""import hug
from pathlib import Path

def identify(request):
    Path("checked").touch()
    if request.authorization != "test member" or Path("revoked").exists():
        raise PermissionError
    return "member"

@hug.ui("/quotes", provide={"_actor": identify}, title="Member quote")
def calculate_shipping(weight: int, *, _actor):
    Path("called").write_text(_actor)
    return weight * 2
""")
        marker = self.project / "checked"
        called = self.project / "called"
        with self.designer() as url:
            state = api(url, "open", target=0)
            self.assertIn("provider", state["source_only"])
            self.assertNotIn("html", state)
            proposal = self.review(url, "dev")
            self.assertFalse(marker.exists())
            run, app = self.start(url, proposal)
            self.assertEqual(app.path, "/quotes")
            self.assertFalse(marker.exists())
            denied, _ = request(app, app.path, status=403)
            self.assertTrue(marker.exists())
            self.assertNotIn("Member quote", denied)
            headers = {"Authorization": "test member"}
            html, cookie = request(app, app.path, headers=headers)
            self.assertIn("Member quote", html)
            self.assertNotIn("_actor", html)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            headers.update(
                {
                    "Cookie": cookie.split(";")[0],
                    "Content-Type": "application/x-www-form-urlencoded",
                }
            )
            data = urlencode({"_hug_csrf": token, "weight": 4})
            result, _ = request(app, app.path, data, headers)
            self.assertIn('<pre id="hug-result">8</pre>', result)
            self.assertEqual(called.read_text(), "member")
            called.unlink()
            (self.project / "revoked").touch()
            request(app, app.path, data, headers, status=403)
            self.assertFalse(called.exists())
            api(url, "stop", id=run)
        self.closed(app)

    def test_ambiguous_registered_routes_do_not_guess_a_destination(self):
        self.source.write_bytes(
            b'import hug\n@hug.ui("/a")\n@hug.ui("/b")\ndef calculate_shipping(): pass\n'
        )
        with self.designer() as url:
            state = api(url, "open", target=0)
            message = api(
                url, "runreview", target=0, revision=state["revision"], status=409
            )
            self.assertIn("single registered form route", message)
            self.assertFalse(api(url, "runstatus")["running"])

    def test_command_binding_stays_a_command(self):
        self.source.write_bytes((EXAMPLES / "expenses/expenses.py").read_bytes())
        with self.designer("submit") as url:
            state = api(url, "open", target=0)
            self.assertEqual(state["surfaces"], ["cli"])
            reason = api(
                url, "runreview", target=0, revision=state["revision"], status=409
            )
            self.assertIn("registered interface", reason)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_form_requires_real_submission_and_stop_is_scoped(self):
        self.source.write_bytes(FORM)
        with (
            patch.dict(os.environ, GUIBUILDER_TEST_SECRET="fixture"),
            self.designer() as url,
        ):
            proposal = self.review(url)
            self.assertEqual(list(self.project.iterdir()), [self.source])
            run, app = self.start(url, proposal)
            self.assertTrue((self.project / "imported").is_file())
            self.assertFalse((self.project / "leaked").exists())
            self.assertEqual(app.path, "/")
            api(url, "run", status=409, **proposal)
            api(url, "runreview", status=409, target=0, revision=proposal["revision"])
            api(url, "stop", status=409, id="another-window")
            html, cookie = request(app)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            self.assertFalse((self.project / "called").exists())
            data = urlencode({"weight": "10", "_hug_csrf": token})
            body, _ = request(
                app,
                "/",
                data,
                {
                    "Cookie": cookie.split(";")[0],
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            self.assertIn("12.5", body)
            self.assertTrue((self.project / "called").is_file())
            self.assertEqual(api(url, "stop", id=run), {"running": False})
            self.closed(app)
            api(url, "run", status=409, **proposal)
            new, other = self.start(url, self.review(url))
            self.assertNotEqual(new, run)
            api(url, "stop", id=run, status=409)
            self.assertEqual(api(url, "runstatus")["id"], new)
        self.closed(other)

    def test_web_starts_at_reviewed_nonroot_page_and_excludes_api_routes(self):
        self.source.write_bytes(
            PAGE
            + b"""
@hug.get("/extra")
def extra():
    return "private route"
"""
        )
        (self.project / "rates.py").write_bytes(self.original)
        with self.designer("home") as url:
            proposal = self.review(url, surface="web", page=True)
            self.assertFalse((self.project / "imported").exists())
            run, app = self.start(url, proposal)
            self.assertEqual(app.path, "/quotes")
            self.assertIn("Rates", request(app, app.path)[0])
            request(app, "/extra", status=404)
            api(url, "stop", id=run)
        self.closed(app)

    def test_page_depends_on_saved_sibling_and_only_loads_on_request(self):
        self.source.write_bytes(PAGE)
        rates = self.project / "rates.py"
        rates.write_bytes(self.original)
        with self.designer("home") as url:
            original = self.review(url, "dev", surface="dev")
            rates.write_bytes(self.original + b"\n# changed\n")
            api(url, "run", status=409, **original)
            self.assertFalse((self.project / "imported").exists())
            run, app = self.start(url, self.review(url, "dev", surface="dev"))
            self.assertEqual(app.path, "/quotes")
            self.assertTrue((self.project / "imported").is_file())
            self.assertFalse((self.project / "opened").exists())
            self.assertIn("Rates", request(app, app.path)[0])
            self.assertTrue((self.project / "opened").exists())
            self.source.write_bytes(PAGE.replace(b'"Rates"', b'"New rates"'))
            deadline = time.monotonic() + 5
            while True:
                with contextlib.suppress(AssertionError, OSError):
                    html, _ = request(app, app.path)
                    if "New rates" in html:
                        break
                if time.monotonic() >= deadline:
                    self.fail("Updated page did not become ready.")
                time.sleep(0.05)
            api(url, "stop", id=run)
        self.closed(app)

    def test_local_executable_cannot_replace_the_installed_cli(self):
        self.source.write_bytes(FORM)
        fake = self.project / f"hug{SUFFIX}"
        fake.write_bytes(b"placeholder")
        with server(
            self.project,
            SCRIPTS / f"hug-studio{SUFFIX}",
            "--source",
            source_argument(self.source),
            "--function",
            NAME,
            "--hug",
            fake,
            *protocol_args(),
            "--no-open",
        ) as url:
            current = api(url, "open", target=0)
            error = api(
                url, "runreview", target=0, revision=current["revision"], status=409
            )
            self.assertIn("one trusted environment", error)
        self.assertCountEqual(self.project.iterdir(), [self.source, fake])

    def test_failed_import_or_invalid_output_is_never_relayed(self):
        with self.designer() as url:
            for line in (
                b'raise RuntimeError("failure-canary")\n',
                b'print("http://127.0.0.1:23456/failure-canary", flush=True)\n',
            ):
                self.source.write_bytes(line + self.original)
                error = api(url, "run", status=409, **self.review(url))
                self.assertNotIn("failure-canary", error)
                self.assertEqual(api(url, "runstatus"), {"running": False})

    def test_stalled_import_times_out_and_releases_the_run(self):
        self.source.write_bytes(b"import time\ntime.sleep(30)\n" + self.original)
        with self.designer() as url:
            draft = self.review(url)
            connection = HTTPConnection(url.hostname, url.port, timeout=16)
            with contextlib.closing(connection):
                connection.request(
                    "POST",
                    "/api",
                    json.dumps({"op": "run", **draft}),
                    {
                        "Content-Type": "application/json",
                        "Origin": f"http://{url.netloc}",
                        "X-GuiBuilder": url.fragment,
                    },
                )
                response = connection.getresponse()
                self.assertEqual(response.status, 409)
                self.assertIn("local address", response.read().decode())
            self.assertEqual(api(url, "runstatus"), {"running": False})


if __name__ == "__main__":
    unittest.main()
