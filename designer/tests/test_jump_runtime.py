"""Exercise the source adapter with a disposable recorder. No GUI launches."""

import json
import os
import shlex
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, NAME, TRIPWIRE, Project, api, server


class Jump(Project):
    def setUp(self):
        super().setUp()
        self.source = self.source.rename(self.project / "rates and fees.py")
        self.source.write_bytes(TRIPWIRE)
        self.tools = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="fake tools "))
        )
        self.program = self.tools / "record source"
        self.record = self.tools / "args.json"

    @contextmanager
    def designer(self, program, kind="vscode", *, whole=False):
        # Always replace any real developer preferences, including fallback variables.
        with (
            patch.dict(
                os.environ,
                HOME=str(self.tools),
                USERPROFILE=str(self.tools),
                HUG_DESIGNER_EDITOR=str(program),
                HUG_DESIGNER_EDITOR_KIND=kind,
                GUIBUILDER_TEST_SECRET="not forwarded",
                EDITOR="unavailable",
                VISUAL="unavailable",
            ),
            server(
                self.project,
                HUG,
                "design",
                self.source.name if whole else f"{self.source.name}:{NAME}",
                "--no-open",
                python=sys.executable,
            ) as url,
        ):
            targets = api(url, "project")["targets"]
            target = next(i for i, t in enumerate(targets) if t["name"] == NAME)
            current = api(url, "open", target=target)
            yield url, {"target": target, "revision": current["revision"]}
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse((self.project / "called").exists())

    def test_location_survives_missing_or_untrusted_configuration(self):
        local = self.project / "editor"
        local.write_text("placeholder", encoding="utf-8")
        local.chmod(0o700)
        for program, kind in (
            ("", ""),
            ("editor", "vscode"),
            (self.program, "jetbrains"),
            (local, "sublime"),
            (sys.executable, "unknown"),
        ):
            with (
                self.subTest(kind=kind),
                self.designer(program, kind) as (url, selection),
            ):
                location = api(url, "location", **selection)
                self.assertEqual(
                    location, {"file": self.source.name, "line": 4, "editor": None}
                )
                denied = api(url, "jump", status=409, **selection)
                self.assertNotIn(str(self.project), denied)
                self.assertNotIn(str(self.tools), denied)
                api(url, "jump", status=400, **selection, line=1)
                api(url, "location", status=400, **selection, path="other.py")
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)

    def test_only_a_shared_definition_used_by_the_saved_page_can_open(self):
        content = b"""import hug
from pathlib import Path
Path("imported").touch()

def notice():
    return hug.text("Collect prints by five")

def unused():
    return hug.text("Different desk")

@hug.page("/")
def calculate_shipping():
    return hug.column(hug.heading("Collection"), notice())
"""
        self.source.write_bytes(content)
        if os.name == "posix":
            self.program.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$@" > "$(dirname "$0")/args.json"\n'
            )
            self.program.chmod(0o700)
        with self.designer(self.program, "vim") as (url, selection):
            for action in ("location", "jump"):
                api(url, action, **selection, section="notice", status=409)
        with self.designer(self.program, "vim", whole=True) as (url, selection):
            location = api(url, "location", **selection, section="notice")
            self.assertEqual(location["line"], 5)
            for helper in (
                "unused",
                "_private",
                "calculate_shipping",
                "other.py:notice",
            ):
                for action in ("location", "jump"):
                    api(url, action, **selection, section=helper, status=409)
            self.assertFalse(self.record.exists())
            if os.name == "posix":
                api(url, "jump", **selection, section="notice")
                self.assertEqual(
                    self.record.read_text().splitlines(),
                    ["+5", "--", str(self.source.resolve())],
                )
            self.source.write_bytes(b"# changed\n" + content)
            for action in ("location", "jump"):
                api(url, action, **selection, section="notice", status=409)
            current = api(url, "open", target=selection["target"])
            self.assertEqual(
                api(
                    url,
                    "location",
                    target=selection["target"],
                    revision=current["revision"],
                    section="notice",
                )["line"],
                6,
            )

    def test_editor_settings_are_never_mixed_across_names(self):
        with patch.dict(
            os.environ, GUIBUILDER_EDITOR=sys.executable, GUIBUILDER_EDITOR_KIND="vim"
        ):
            for name in ("HUG_DESIGNER_EDITOR", "HUG_DESIGNER_EDITOR_KIND"):
                os.environ.pop(name, None)

            def check(expected):
                with server(
                    self.project,
                    HUG,
                    "design",
                    f"{self.source.name}:{NAME}",
                    "--no-open",
                    python=sys.executable,
                ) as url:
                    opened = api(url, "open", target=0)
                    location = api(
                        url, "location", target=0, revision=opened["revision"]
                    )
                    self.assertEqual(location["editor"] is not None, expected)

            check(True)
            os.environ["HUG_DESIGNER_EDITOR_KIND"] = "vscode"
            check(False)
            del os.environ["HUG_DESIGNER_EDITOR_KIND"]
            os.environ["HUG_DESIGNER_EDITOR"] = sys.executable
            check(False)

    def test_failed_dispatch_preserves_copyable_location(self):
        if os.name == "nt":
            attempts = [
                (".cmd", b"@echo private-canary > unexpected\r\n", None),
                (".bat", b"@echo private-canary > unexpected\r\n", None),
                (".exe", b"Invalid PE file", "Could not start"),
            ]
        else:
            attempts = [
                ("", b"#!/no-such-guibuilder-editor-interpreter\n", "Could not start"),
                (
                    "",
                    b"#!/bin/sh\necho private-canary >&2\nexit 23\n",
                    "closed with an error",
                ),
            ]
        for suffix, command, message in attempts:
            program = self.program.with_suffix(suffix)
            program.write_bytes(command)
            program.chmod(0o700)
            with (
                self.subTest(suffix=suffix, message=message),
                self.designer(program, "vim") as (
                    url,
                    selection,
                ),
            ):
                location = api(url, "location", **selection)
                self.assertEqual(location["editor"], "Vim" if message else None)
                denial = api(url, "jump", **selection, status=409)
                if message:
                    self.assertIn(message, denial)
                self.assertNotIn("private-canary", denial)
                self.assertNotIn(str(self.tools), denial)
                self.assertNotIn(str(self.project), denial)
                self.assertEqual(api(url, "location", **selection), location)
                self.assertEqual(self.source.read_bytes(), TRIPWIRE)
                self.assertFalse((self.tools / "unexpected").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX recorder")
    def test_only_explicit_jump_dispatches_exact_arguments(self):
        # A venv path can contain spaces or exceed the kernel's shebang limit.
        # Only the disposable recorder uses a shell. Preserve each argument.
        self.program.write_text(
            f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I "$0.py" "$@"\n',
            encoding="utf-8",
        )
        self.program.with_suffix(".py").write_text(
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "out = Path(__file__).with_name('args.json')\n"
            "temporary = out.with_suffix('.tmp')\n"
            "temporary.write_text(json.dumps([sys.argv[1:], str(Path.cwd()), 'GUIBUILDER_TEST_SECRET' in os.environ]))\n"
            "temporary.replace(out)\n",
            encoding="utf-8",
        )
        self.program.chmod(0o700)
        self.source = self.source.rename(self.project / "rates $number; extras.py")
        line = f"{self.source.resolve()}:4"
        for kind, expected in (
            ("vscode", ["--goto", line]),
            ("sublime", [line]),
            ("jetbrains", ["--line", "4", str(self.source.resolve())]),
            ("emacs", ["+4", str(self.source.resolve())]),
            ("vim", ["+4", "--", str(self.source.resolve())]),
            ("nvim", ["+4", "--", str(self.source.resolve())]),
        ):
            with (
                self.subTest(kind=kind),
                self.designer(self.program, kind) as (url, selection),
            ):
                info = api(url, "location", **selection)
                self.assertTrue(info["editor"])
                self.assertFalse(self.record.exists())
                self.assertEqual(api(url, "jump", **selection), info | {"opened": True})
                deadline = time.monotonic() + 3
                while not self.record.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                argv, cwd, leaked = json.loads(self.record.read_text(encoding="utf-8"))
                self.assertEqual(argv, expected)
                self.assertEqual(Path(cwd), self.tools.resolve())
                self.assertFalse(leaked)
                self.record.unlink()
                self.source.write_bytes(b"\n" + TRIPWIRE)
                for op in ("location", "jump"):
                    api(url, op, **selection, status=409)
                refreshed = api(url, "open", target=0)
                current = api(url, "location", target=0, revision=refreshed["revision"])
                self.assertEqual(current["line"], 5)
                self.source.write_bytes(TRIPWIRE)
        self.assertFalse(self.record.exists())
        self.assertEqual(list(self.project.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()
