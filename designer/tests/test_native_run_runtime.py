"""Trusted native launches through the installed editor's private pipe."""

import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    HUG,
    NAME,
    SCRIPTS,
    SUFFIX,
    Project,
    protocol_args,
    request,
    source_argument,
)

MARKER = b"""from pathlib import Path
Path("imported").touch()
"""
FORM = b"""
def calculate_shipping(weight: float, international: bool = False):
    Path("called").touch()
    return weight * (4.50 if international else 1.25)
"""
PAGE = b"""import hug
from rates import calculate_shipping

@hug.page("/")
def home():
    return hug.column(hug.heading("Quotes"), hug.form(calculate_shipping))

@hug.page("/notes")
def notes():
    return hug.heading("Notes")
"""


GUARDED = b"""import hug

def identify(request) -> str:
    Path("identity").touch()
    raise PermissionError

@hug.page("/", provide={"_actor":identify})
def home(*, _actor):
    return hug.heading("Private")
"""


class NativeRun(Project):
    @contextmanager
    def editor(self, name=NAME):
        args = [
            "--source",
            source_argument(self.source),
            "--function",
            name,
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        with (
            patch.dict(
                os.environ,
                STUDIO_TEST_SECRET="private",
                PATH=os.environ.get("PATH", "")
                + os.pathsep
                + "studio-parent-path-canary",
                PYTHONPATH="unused",
                BROWSER="unused",
            ),
            Session(SCRIPTS / f"hug-studio{SUFFIX}", args, native=True) as session,
        ):

            def ask(op, *, ok=True, **payload):
                if ok:
                    return session.request(op, **payload)
                with self.assertRaises(StudioError) as err:
                    session.request(op, **payload)
                return str(err.exception)

            yield ask

    def review(self, ask, *, page=False, sign_in=False, route="/"):
        selection = {"target": 0, "revision": ask("open", target=0)["revision"]}
        review = ask("runreview", **selection)
        self.assertEqual(review["kind"], "native")
        self.assertEqual(review["route"], route if page else None)
        self.assertIs(review["sign_in"], sign_in)
        file = Path(review["file"])
        self.assertEqual(file.name, self.source.name)
        self.assertFalse(file.is_absolute())
        self.assertNotIn("..", file.parts)
        if file.parent != Path("."):
            self.assertEqual(file.resolve(), self.source.resolve())
        self.assertNotIn("url", review)
        self.assertNotIn(str(self.project), str(review))
        return selection | {"approval": review["approval"], "trust": True}

    @unittest.skipUnless(sys.platform.startswith("linux"), "Requires Linux")
    def test_default_without_display_is_actionable_and_import_free(self):
        import subprocess

        self.source.write_bytes(MARKER + FORM)
        env = dict(os.environ, HUG_PYTHON=sys.executable)
        for name in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(name, None)
        result = subprocess.run(
            [HUG, "design", NAME],
            check=False,
            cwd=self.project,
            env=env,
            timeout=10,
            text=True,
            capture_output=True,
        )
        self.assertGreater(result.returncode, 0)
        self.assertIn("hug design --web", result.stderr)
        self.assertRegex(result.stderr, "desktop session|Flutter studio bundle")
        self.assertFalse(result.stdout)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_approval_single_use_stale_source_settings_and_no_client_paths(self):
        self.source.write_bytes(MARKER + FORM)
        with self.editor() as ask:
            self.assertEqual(ask("runstatus"), {"running": False})
            first = self.review(ask)
            for unknown in (
                {"argv": []},
                {"kind": "dev"},
                {"source": "other.py"},
                {"sign_in": True},
            ):
                ask("run", ok=False, **first, **unknown)
            ask("run", ok=False, **(first | {"trust": False}))
            ask("run", ok=False, **first)
            for bad in ({"revision": "older"}, {"approval": "other"}, {"target": 3}):
                ask("run", ok=False, **(self.review(ask) | bad))
            start = self.review(ask)
            self.settings.write_text('[calculate_shipping]\nbutton="Quote"\n')
            ask("run", ok=False, **start)
            start = self.review(ask)
            self.source.write_bytes(MARKER + FORM + b"# changed\n")
            ask("run", ok=False, **start)
            self.assertEqual(ask("runstatus"), {"running": False})
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_page_approval_binds_sibling_and_never_substitutes_a_root(self):
        rates = self.project / "rates.py"
        rates.write_bytes(self.original)
        self.source.write_bytes(MARKER + PAGE)
        with self.editor("notes") as ask:
            proposal = self.review(ask, page=True, route="/notes")
            ask("run", ok=False, **proposal, route="/")
            self.source.write_bytes(MARKER + PAGE.replace(b"/notes", b"/other"))
            ask("run", ok=False, **proposal)
        self.source.write_bytes(MARKER + PAGE)
        with self.editor("home") as ask:
            proposal = self.review(ask, page=True)
            rates.write_bytes(self.original + b"# external change\n")
            ask("run", ok=False, **proposal)
        self.assertCountEqual(self.project.iterdir(), [self.source, rates])

    def test_ambiguous_page_never_runs_as_a_standalone_function(self):
        self.source.write_bytes(MARKER + GUARDED + b"\nimport hug\n")
        with self.editor("home") as ask:
            opened = ask("open", target=0)
            self.assertEqual(opened["page"]["route"], "/")
            # Discovery knows this is a page. The provider-aware projection
            # is still opaque, so a form or public launch would be wrong.
            self.assertEqual(opened["page"]["root"]["kind"], "opaque")
            error = ask("runreview", ok=False, target=0, revision=opened["revision"])
            self.assertIn("verified component page", error)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_guarded_root_approval_is_explicit_and_does_not_sign_in(self):
        self.source.write_bytes(MARKER + GUARDED)
        with self.editor("home") as ask:
            proposal = self.review(ask, page=True, sign_in=True)
            ask("run", ok=False, **proposal, sign_in=False)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_native_editor_serves_web_functions_and_pages(self):
        (self.project / "rates.py").write_bytes(self.original)
        for name, source, label in ((NAME, FORM, "Weight"), ("home", PAGE, "Quotes")):
            self.source.write_bytes(MARKER + source)
            with self.editor(name) as ask:
                selected = {"target": 0, "revision": ask("open", target=0)["revision"]}
                prior = ask("runreview", **selected, surface="native")
                review = ask("runreview", **selected, surface="web")
                self.assertEqual(review["kind"], "web")
                self.assertNotIn("url", review)
                self.assertFalse((self.project / "imported").exists())
                ask("run", **selected, approval=prior["approval"], trust=True, ok=False)
                review = ask("runreview", **selected, surface="web")
                run = ask("run", **selected, approval=review["approval"], trust=True)
                url = urlsplit(run["url"])
                self.assertEqual((url.hostname, url.path), ("127.0.0.1", "/"))
                self.assertIn(label, request(url, "/")[0])
                self.assertFalse((self.project / "called").exists())
                self.assertFalse(ask("stop", id=run["id"])["running"])
                (self.project / "imported").unlink()

    def test_web_form_and_command_bindings_are_not_temporary_native_forms(self):
        for decorator in ('@hug.ui("/quotes")', '@hug.cli("quote")'):
            self.source.write_text(
                "import hug\n"
                + decorator
                + "\ndef calculate_shipping(weight: float): pass\n"
            )
            with self.editor() as ask:
                rev = ask("open", target=0)["revision"]
                ask("runreview", ok=False, target=0, revision=rev)
        self.assertEqual(list(self.project.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()
