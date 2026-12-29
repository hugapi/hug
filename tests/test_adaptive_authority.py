"""Cross-check application selection and trust using the installed launcher."""

import json
import tempfile
import unittest
from pathlib import Path

import test_web_command
from flutter_client import HAS_FLUTTER, client
from test_runtime import request

PLAIN = '''
from pathlib import Path
Path("imported").touch()

def quote(weight: float):
    """Estimate postage.
    >>> quote(713994)
    713994
    """
    Path("called").touch()
    return weight

def estimate(days: int):
    """>>> estimate(713994)
    713994
    """
    Path("called").touch()
    return days

def _internal(note: str):
    """Private implementation note."""
    Path("called").touch()
'''

PROTECTED = """
from pathlib import Path
import hug

def identify(request):
    if request.authorization != "Example staff":
        raise PermissionError
    return "librarian"

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.heading("Desk for " + _actor)

@hug.post("/issue")
def issue(book: str):
    Path("called").touch()
"""


class AdaptiveAuthority(unittest.TestCase):
    setUp = test_web_command.WebCommand.setUp
    launch = test_web_command.WebCommand.launch
    command = test_web_command.WebCommand.command

    def write(self, source):
        (self.root / "desk.py").write_text(source, encoding="utf-8")

    def catalog(self):
        return json.loads(
            self.command(
                "library", "desk", "--root", str(self.root), "--json", expected=0
            )
        )

    def test_declared_page_and_provider_own_root_even_without_exports(self):
        for exports in ("", "__all__ = []\n"):
            self.write(exports + PROTECTED + PLAIN)
            with (
                self.subTest(exports=exports),
                self.launch("web", "--no-open", ".") as host,
            ):
                status, _, denied = request(host)
                self.assertEqual(status, 403)
                self.assertNotIn("librarian", denied)
                status, _, body = request(host, Authorization="Example staff")
                self.assertEqual(status, 200)
                self.assertIn("Desk for librarian", body)
                self.assertNotIn("data-hug-form", body)
                self.assertNotIn("Estimate postage", body)
                self.assertEqual(request(host, {"book": "A"}, path="/issue")[0], 404)
        self.assertFalse((self.root / "called").exists())

    def test_only_supported_forms_and_no_new_api_routes(self):
        self.write(
            PLAIN
            + '''
def untyped(data):
    """Unreviewed control."""
    Path("called").touch()
'''
        )
        data = self.catalog()
        self.assertEqual(
            {item["name"] for item in data["callables"]},
            {"estimate", "quote", "untyped"},
        )
        self.assertNotIn("713994", str(data))
        self.assertNotIn("Private implementation", str(data))
        self.assertFalse((self.root / "imported").exists())
        with self.launch("web", "--no-open", ".") as host:
            status, _, body = request(host)
            self.assertEqual(status, 200)
            self.assertEqual(body.count("<form"), 2)
            self.assertIn("Estimate postage.", body)
            for hidden in ("713994", "Private implementation", "Unreviewed control"):
                self.assertNotIn(hidden, body)
            for path in ("/quote", "/estimate", "/untyped", "/openapi.json"):
                for fields in (None, {"weight": "3"}):
                    self.assertEqual(request(host, fields, path=path)[0], 404)
        self.assertFalse((self.root / "called").exists())

    def test_untyped_module_needs_a_choice_before_import(self):
        self.write(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def echo(text): return text\n"
            "def repeat(text, count): return text * count\n"
        )
        error = self.command("web", "--no-open", ".")
        self.assertIn("supported public inputs", error)
        self.assertIn("desk.py:echo", error)
        self.assertIn("desk.py:repeat", error)
        self.assertFalse((self.root / "imported").exists())

    def test_implicit_selection_cannot_detach_helper_from_guarded_private_page(self):
        source = """
import hug

def quote(weight: float): return weight
def _identify(request): raise PermissionError
def _home(*, _actor): return hug.form(quote)

register = REGISTER
register("/", provide={"_actor": _identify})(_home)
"""
        for register in ("hug.page", 'getattr(hug, "page")'):
            self.write(source.replace("REGISTER", register))
            for command in ("ui", "web"):
                for target in (".", "desk.py"):
                    with self.subTest(
                        register=register, command=command, target=target
                    ):
                        error = self.command(command, "--no-open", target)
                        self.assertIn(
                            "Choose an authored interface or a plain module.", error
                        )

    def test_implicit_selection_rechecks_public_function_identity(self):
        self.write('''
def quote(weight: float): return weight
def _internal(weight: float):
    """Private implementation note."""
    return weight

globals()["quote"] = _internal
''')
        for command in ("ui", "web"):
            for target in (".", "desk.py"):
                with self.subTest(command=command, target=target):
                    error = self.command(command, "--no-open", target)
                    self.assertIn(
                        "Check the public signatures before opening these tools.", error
                    )
                    self.assertNotIn("Private implementation", error)

    def test_static_and_runtime_registrations_never_become_temporary_forms(self):
        for registration in (
            'hug.post("/issue")(quote)',
            'register = hug.post\nregister("/issue")(quote)',
        ):
            with self.subTest(registration=registration):
                self.write(PLAIN + "\nimport hug\n" + registration + "\n")
                self.command("web", "--no-open", ".")
                self.command("web", "--no-open", "desk.py:quote")
                self.assertFalse((self.root / "called").exists())

    def test_explicit_external_module_uses_its_own_settings(self):
        (self.root / "hug.layout.toml").write_text(
            '[project]\nlayout="grid"\n', encoding="utf-8"
        )
        with tempfile.TemporaryDirectory(prefix="other tools ") as folder:
            outside = Path(folder).resolve() / "desk.py"
            outside.write_text(PLAIN, encoding="utf-8")
            outside.with_name("hug.layout.toml").write_text(
                '[project]\nlayout="stack"\n', encoding="utf-8"
            )
            with self.launch("web", "--no-open", str(outside)) as host:
                status, _, body = request(host)
                self.assertEqual(status, 200)
                self.assertIn('data-layout="stack"', body)
                self.assertEqual(body.count("<form"), 2)

    def test_reviewed_file_cannot_switch_directory_or_survive_layout_edit(self):
        self.write(PLAIN)
        revision = self.catalog()["module_review"]
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder).resolve() / "desk.py"
            outside.write_text(PLAIN, encoding="utf-8")
            self.command("ui", "--project-review", revision, str(outside))
        (self.root / "hug.layout.toml").write_text(
            '[project]\nlayout="stack"\n', encoding="utf-8"
        )
        self.assertNotEqual(self.catalog()["module_review"], revision)
        if HAS_FLUTTER:
            with client("raise AssertionError('unexpected launch')") as env:
                error = self.command(
                    "ui", "--project-review", revision, "desk.py", env=env
                )
        else:
            error = self.command("ui", "--project-review", revision, "desk.py")
        self.assertIn("changed" if HAS_FLUTTER else "Flutter client missing", error)
        self.assertFalse((self.root / "imported").exists())

    def test_hidden_tools_stay_out_of_implicit_launch_and_remain_explicit(self):
        settings = self.root / "hug.layout.toml"
        self.write(PLAIN)
        settings.write_text(
            '[modules."desk.py"]\nhidden=["desk.py:estimate","desk.py:quote"]\n',
            encoding="utf-8",
        )
        for target in (".", "desk.py"):
            for command in ("web", "ui"):
                self.assertIn(
                    "All tools are hidden", self.command(command, "--no-open", target)
                )
        self.assertEqual(self.catalog()["module_capability"], "unavailable")
        self.assertFalse((self.root / "imported").exists())
        with self.launch("web", "--no-open", "desk.py:quote") as host:
            self.assertIn("Estimate postage", request(host)[2])
        settings.write_text(
            '[modules."desk.py"]\nhidden=["desk.py:quote"]\n', encoding="utf-8"
        )
        with self.launch("web", "--no-open", ".") as host:
            html = request(host)[2]
            self.assertIn("Estimate", html)
            self.assertNotIn("postage", html)
        self.assertFalse((self.root / "called").exists())

    def test_hiding_sole_function_or_stale_settings_never_falls_back(self):
        self.write(PLAIN.split("def estimate")[0])
        settings = self.root / "hug.layout.toml"
        for name in ("quote", "removed"):
            settings.write_text(
                f'[modules."desk.py"]\nhidden=["desk.py:{name}"]\n', encoding="utf-8"
            )
            self.assertIn("hidden", self.command("web", "--no-open", "."))
            self.assertFalse((self.root / "imported").exists())
