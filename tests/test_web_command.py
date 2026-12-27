"""Launch the installed web command on loopback without opening a browser."""

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from test_preview import offline, preview
from test_runtime import FIXTURE, HUG, request, server_process
from test_web_application import APP


def semantic_command(args):
    """These tests exercise server-rendered HTML and no-script submissions."""
    if args[0] == "web" and "--html" not in args:
        return (HUG, "web", "--html", *args[1:])
    return (HUG, *args)


class WebCommand(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug web "))
        )
        self.env = dict(
            os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
        )

    @contextmanager
    def launch(self, *args, start="/"):
        self.assertIn("--no-open", args)
        out, err = self.root / "stdout", self.root / "stderr"
        with server_process(
            semantic_command(args), cwd=self.root, env=self.env, output=out, errors=err
        ) as child:
            deadline = time.monotonic() + 10
            while b"\n" not in out.read_bytes():
                if child.poll() is not None or time.monotonic() > deadline:
                    self.fail(err.read_text(errors="replace"))
                time.sleep(0.01)
            url = out.read_bytes().splitlines()[0].decode()
            self.assertRegex(url, r"^http://127\.0\.0\.1:\d+" + re.escape(start) + "$")
            yield urlsplit(url).netloc

    def test_named_untyped_preview_rechecks_rows_after_annotation_change(self):
        script = self.root / "file.py"
        script.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def greeting(name):\n"
            "    assert not greeting.__annotations__\n"
            '    with open("calls", "a") as log: log.write(repr(name) + "\\n")\n'
            '    return f"Hello {name}"\n'
        )
        (self.root / "file.hug.toml").write_text("[greeting.fields.name]\nrows=3\n")
        info = json.loads(
            self.command("inspect", "greeting", "--json", "--presentation", expected=0)
        )
        self.assertIsNone(info["fields"][0]["type"])
        self.assertEqual(info["selected_text"], ["name"])
        with preview(self.root, "web", "--preview", "--no-open", "greeting") as get:
            self.assertIn('<textarea rows="3"', get()[1])
            script.write_text("def greeting(name: unknown()): pass")
            self.assertEqual(get()[0], 400)
        self.assertFalse((self.root / "imported").exists())
        self.assertIn("rows:", self.command("web", "--preview", "greeting"))
        self.assertFalse((self.root / "calls").exists())

    def test_named_text_selection_rejects_rebound_functions(self):
        for replacement in (
            "greeting = _helper",
            "def greeting(name, *, count: int = 2): return count",
            "def greeting(name, *, _actor='private'): return name",
        ):
            (self.root / "file.py").write_text(
                "def greeting(name): return name\n"
                "def _helper(name): return name\n"
                f"if True:\n    {replacement}\n"
            )
            self.assertIn("changed", self.command("web", "--no-open", "greeting"))

    def test_explicit_text_submission_is_distinct_from_omission(self):
        (self.root / "file.py").write_text(
            "def greeting(name):\n"
            "    assert not greeting.__annotations__\n"
            '    with open("calls", "a") as log: log.write(repr(name) + "\\n")\n'
            '    return f"Hello {name}"\n'
        )
        with self.launch("web", "file.py:greeting", "--no-open") as host:
            for value in (None, "", "007", "  Ada  "):
                _, cookie, form = request(host)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', form)[1]
                data = {"_hug_csrf": token}
                if value is not None:
                    data["name"] = value
                status, _, result = request(host, data, Cookie=cookie.split(";", 1)[0])
                self.assertEqual(status, 400 if value is None else 200)
                if value is not None:
                    self.assertIn(f' id="hug-result">Hello {value}</pre>', result)
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(), ["''", "'007'", "'  Ada  '"]
        )

    def test_function_target_is_the_same_live_form_as_ui_web(self):
        shutil.copy(FIXTURE, self.root)
        for args in (
            ("web", "--no-open", "calculate_shipping"),
            ("web", "--no-open", "file.py"),
            ("web", "file.py:calculate_shipping", "--no-open"),
            ("ui", "--web", "--no-open", "calculate_shipping"),
        ):
            with self.subTest(args=args), self.launch(*args) as host:
                status, cookie, form = request(host)
                self.assertEqual(status, 200)
                self.assertIn("Calculate Shipping", form)
                headers = {"Cookie": cookie.split(";", 1)[0]}
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', form)[1]
                fields = {"weight": "10", "international": "true"}
                self.assertEqual(request(host, fields, **headers)[0], 403)
                status, _, result = request(
                    host, dict(fields, _hug_csrf=token), **headers
                )
                self.assertEqual(status, 200)
                self.assertIn('id="hug-result">45.0</pre>', result)

    def test_reviewed_module_rechecks_inherited_order_before_import(self):
        package = self.root / "tools"
        package.mkdir()
        marker = self.root / "imported"
        (package / "__init__.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n', encoding="utf-8"
        )
        file = package / "shipping.py"
        file.write_text(
            FIXTURE.read_text(encoding="utf-8")
            + "\ndef sum(number1: int, number2: int): return number1 + number2\n",
            encoding="utf-8",
        )
        settings = self.root / "hug.layout.toml"
        settings.write_text(
            '[project]\nlayout="grid"\n[packages.tools]\nlayout="stack"\n'
            '[modules."tools/shipping.py"]\norder=["tools/shipping.py:sum"]\n',
            encoding="utf-8",
        )
        catalog = json.loads(
            self.command(
                "library", "tools.shipping", "--root", ".", "--json", expected=0
            )
        )
        self.assertFalse(marker.exists())
        args = (
            "web",
            "--no-open",
            "--project-review",
            catalog["module_review"],
            "tools/shipping.py",
        )
        with self.launch(*args) as host:
            html = request(host)[2]
            self.assertIn('data-layout="stack"', html)
            self.assertLess(
                html.index('data-hug-form="sum"'),
                html.index('data-hug-form="calculate_shipping"'),
            )
            self.assertEqual(request(host, path="/sum")[0], 404)
        self.assertTrue(marker.is_file())
        marker.unlink()
        settings.write_text("", encoding="utf-8")
        self.assertIn("changed", self.command(*args))
        self.assertFalse(marker.exists())

    def test_package_named_project_overrides_only_its_own_inherited_settings(self):
        for name in ("project", "projector"):
            package = self.root / name
            package.mkdir()
            (package / "__init__.py").touch()
            (package / "tools.py").write_text(
                "def length(x: int): return x\ndef weight(x: int): return x\n",
                encoding="utf-8",
            )
        (self.root / "hug.layout.toml").write_text(
            '[project]\nlayout="grid"\n'
            'order=["project/tools.py:weight", "projector/tools.py:weight"]\n'
            '[packages.project]\nlayout="stack"\norder=["project/tools.py:length"]\n',
            encoding="utf-8",
        )
        for package, layout, order in (
            ("project", "stack", ["length", "weight"]),
            ("projector", "grid", ["weight", "length"]),
        ):
            with (
                self.subTest(package=package),
                self.launch("web", "--no-open", f"{package}/tools.py") as host,
            ):
                status, _, html = request(host)
                self.assertEqual(status, 200)
                self.assertIn(f'data-layout="{layout}"', html)
                self.assertEqual(re.findall(r'data-hug-form="([^"]+)"', html), order)

    def test_application_target_keeps_registered_page_and_asset_boundaries(self):
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        assets = self.root / "public"
        assets.mkdir()
        (assets / "style.css").write_text("body { color: navy }")
        with self.launch("web", "app.py", "--no-open") as host:
            self.assertIn("Welcome to the library", request(host)[2])
            self.assertIn("Open until six", request(host, path="/hours")[2])
            self.assertEqual(request(host, path="/assets/style.css")[0], 200)
            self.assertEqual(request(host, path="/loans")[0], 403)
            authorized = request(host, path="/loans", Authorization="Example librarian")
            self.assertIn("Loans for Ada", authorized[2])
            for path in ("/books", "/estimate", "/openapi.json"):
                self.assertEqual(request(host, path=path)[0], 404)
            self.assertEqual(request(host, {}, path="/order")[0], 404)
            self.assertFalse((self.root / "api-called").exists())

    def test_preview_does_not_require_python_or_import_the_function(self):
        (self.root / "app.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def quote(weight: float): raise AssertionError\n"
        )
        with preview(self.root, "web", "--preview", "--no-open", "quote") as get:
            status, page = get()
            self.assertEqual(status, 200)
            self.assertIn("Preview only", page)
            self.assertNotIn("<form", page)
            self.assertEqual(get(method="POST")[0], 405)
        self.assertFalse((self.root / "imported").exists())

    def command(self, *args, env=None, expected=2):
        out, err = self.root / "stdout", self.root / "stderr"
        with server_process(
            semantic_command(args),
            cwd=self.root,
            env=env or self.env,
            output=out,
            errors=err,
        ) as child:
            code = child.wait(timeout=10)
        output = out.read_text(errors="replace")
        error = err.read_text(errors="replace")
        self.assertEqual(code, expected, error)
        self.assertNotIn("http://127.0.0.1:", output)
        self.assertNotIn("Traceback", error)
        if expected:
            self.assertTrue(error.strip())
            return error
        return output

    def test_help_works_without_python(self):
        help_text = self.command("web", "--help", env=offline(), expected=0)
        for term in ("hug web", "--no-open", "--preview", "--page"):
            self.assertIn(term, help_text)

    def test_invalid_options_are_rejected_before_import(self):
        (self.root / "app.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\nraise AssertionError\n'
        )
        for flags in (
            ("--native",),
            ("--sign-in",),
            ("--sign-in", "--page", "/review"),
            ("--preview", "--page", "/review"),
            ("--page", "/review/{book_id}"),
        ):
            for args in ((*flags, "app.py"), ("app.py", *flags)):
                with self.subTest(args=args):
                    self.command("web", "--no-open", *args)
                    self.assertFalse((self.root / "imported").exists())
        self.command("ui", "--web", "--no-open", "--page", "/review", "app.py")
        self.command("web", "--no-open", "--page", "/review", "app.py:review")
        self.assertFalse((self.root / "imported").exists())

    def test_start_page_is_a_registered_page_without_requiring_root(self):
        (self.root / "app.py").write_text(
            """
from pathlib import Path
import hug

def identify(request):
    if request.authorization != "Example librarian":
        raise PermissionError
    return "Ada"

@hug.page("/review", provide={"_actor": identify})
def review(*, _actor):
    return hug.heading("Review for " + _actor)

@hug.page("/books/{book_id}")
def detail(book_id: int):
    return hug.heading("Book " + str(book_id))

@hug.get("/api")
def api():
    Path("api-called").touch()
    return []
"""
        )
        for args in (("--page", "/review", "app.py"), ("app.py", "--page", "/review")):
            with (
                self.subTest(args=args),
                self.launch("web", "--no-open", *args, start="/review") as host,
            ):
                self.assertEqual(request(host)[0], 404)
                self.assertEqual(request(host, path="/review")[0], 403)
                authorized = request(
                    host, path="/review", Authorization="Example librarian"
                )
                self.assertIn("Review for Ada", authorized[2])
                self.assertIn("Book 7", request(host, path="/books/7")[2])
                self.assertEqual(request(host, path="/api")[0], 404)
                self.assertEqual(request(host, path="/openapi.json")[0], 404)
        for route in ("/unknown", "/api", "/books/7"):
            with self.subTest(route=route):
                message = self.command("web", "--no-open", "--page", route, "app.py")
                self.assertIn("@hug.page", message)
                self.assertIn(route, message)
        self.assertFalse((self.root / "api-called").exists())
