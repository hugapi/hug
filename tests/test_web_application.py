"""An explicit browser application opens the pages a developer registered."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from test_preview import preview
from test_runtime import FIXTURE, HUG, api_request, request, server, server_process

APP = """
from pathlib import Path
import hug

__all__ = []
hug.assets("/assets", directory="public")
hug.site(navigation=[("Library", "/"), ("Opening hours", "/hours")])

def identify(request):
    if request.authorization != "Example librarian":
        raise PermissionError
    return "Ada"

@hug.page("/")
def home():
    return hug.heading("Welcome to the library")

@hug.page("/hours")
def hours():
    return hug.heading("Open until six")

@hug.page("/loans", provide={"_actor": identify})
def loans(*, _actor):
    return hug.heading("Loans for " + _actor)

@hug.get("/books")
def books():
    Path("api-called").touch()
    return []

@hug.post("/order")
def order():
    Path("api-called").touch()

@hug.ui("/estimate")
def estimate(days: int):
    Path("api-called").touch()
    return days * 2
"""


class WebApplication(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug web "))
        ).resolve()
        self.site = self.root / "library demo"
        self.site.mkdir()
        self.file = self.site / "app.py"
        self.target = self.file.relative_to(self.root).as_posix()
        self.env = dict(os.environ, HUG_PYTHON=sys.executable, BROWSER="unavailable")

    def launch(self, *args):
        output, errors = self.root / "out", self.root / "err"
        child = self.enterContext(
            server_process(
                [HUG, "ui", "--web", "--no-open", *args],
                cwd=self.root,
                env=self.env,
                output=output,
                errors=errors,
            )
        )
        deadline = time.monotonic() + 10
        while b"\n" not in output.read_bytes():
            if child.poll() is not None or time.monotonic() > deadline:
                self.fail(errors.read_text(errors="replace"))
            time.sleep(0.01)
        url = urlsplit(output.read_bytes().splitlines()[0].decode())
        self.assertEqual((url.scheme, url.hostname), ("http", "127.0.0.1"))
        return url.netloc

    def test_real_shipping_app_opens_both_pages_from_parent(self):
        for name in ("app.py", "file.py"):
            shutil.copy(FIXTURE.parent / name, self.site / name)
        host = self.launch(self.target)
        status, _, home = request(host)
        self.assertEqual(status, 200)
        self.assertIn("Shipping calculator", home)
        self.assertIn('href="/packing"', home)
        self.assertIn("Packing guide", request(host, path="/packing")[2])

    def test_board_command_from_the_guide_saves_a_public_message(self):
        project = Path(__file__).resolve().parents[1]
        guide = (project / "docs/commands.md").read_text(encoding="utf-8")
        self.assertIn("`hug ui --web board.py`", guide)
        shutil.copy(project / "examples/board/board.py", self.root)
        host = self.launch("board.py")
        status, cookie, page = request(host)
        self.assertEqual(status, 200)
        self.assertIn("Post board", page)
        fields = {
            "_hug_form": "create_post",
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "email": "ada@example.org",
            "text": "Bring the library books",
        }
        self.assertEqual(request(host, fields, Cookie=cookie.split(";")[0])[0], 303)
        # A fresh browser sees the public row without the author's retained email.
        status, _, page = request(host)
        self.assertEqual(status, 200)
        self.assertEqual(page.count(fields["text"]), 1)
        self.assertNotIn(fields["email"], page)

    def test_quickstart_link_leads_to_the_same_calculation(self):
        guide = Path(__file__).resolve().parents[1] / "research/usability/quickstart.md"
        text = guide.read_text(encoding="utf-8")
        clock, app = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
        (self.root / "clock.py").write_text(clock, encoding="utf-8")
        (self.root / "app.py").write_text(app, encoding="utf-8")
        self.assertIn("`hug ui --web app.py`", text)
        command = re.search(r"`hug run (minutes [0-9]+ --extra [0-9]+)`", text)[1]
        value = subprocess.check_output(
            [HUG, "run", *command.split()],
            cwd=self.root,
            env=self.env,
            timeout=10,
            text=True,
        ).strip()
        self.assertEqual(value, "125")
        with server(self.root, "minutes", api=True) as api:
            status, response = api_request(api, "/minutes", '{"hours":2,"extra":5}')
            self.assertEqual(status, 200)
            self.assertEqual(response.decode().strip(), value)
        host = self.launch("app.py")
        status, _, home = request(host)
        self.assertEqual(status, 200)
        self.assertIn('href="/clock"', home)
        status, cookie, page = request(host, path="/clock")
        self.assertEqual(status, 200)
        hidden = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        session = cookie.split(";")[0]
        status, _, _ = request(
            host, dict(hidden, hours=2, extra=5), path="/clock", Cookie=session
        )
        self.assertEqual(status, 303)
        status, _, page = request(host, path="/clock", Cookie=session)
        self.assertEqual(status, 200)
        self.assertIn(f"<pre>{value}</pre>", page)

    def test_only_registered_pages_and_explicit_assets(self):
        self.file.write_text(APP, encoding="utf-8")
        public = self.site / "public"
        public.mkdir()
        css = "body { color: navy }"
        (public / "style.css").write_text(css, encoding="utf-8")
        host = self.launch(self.target)
        self.assertIn("Welcome to the library", request(host)[2])
        self.assertIn("Open until six", request(host, path="/hours")[2])
        self.assertEqual(request(host, path="/assets/style.css")[2], css)
        self.assertEqual(request(host, path="/loans")[0], 403)
        allowed = request(host, path="/loans", Authorization="Example librarian")
        self.assertEqual(allowed[0], 200)
        self.assertIn("Loans for Ada", allowed[2])
        for path, data in (
            ("/books", None),
            ("/order", {}),
            ("/estimate", None),
            ("/estimate", {"days": "4"}),
            ("/openapi.json", None),
        ):
            with self.subTest(path=path, data=data):
                self.assertEqual(request(host, data, path=path)[0], 404)
        self.assertFalse((self.root / "api-called").exists())

    def test_guarded_root_does_not_become_public(self):
        (self.site / "public").mkdir()
        self.file.write_text(
            APP.replace('@hug.page("/")', '@hug.page("/welcome")').replace(
                '@hug.page("/loans",', '@hug.page("/",'
            ),
            encoding="utf-8",
        )
        host = self.launch(self.target)
        status, _, body = request(host)
        self.assertEqual(status, 403)
        self.assertNotIn("Loans for", body)
        self.assertIn(
            "Loans for Ada", request(host, Authorization="Example librarian")[2]
        )

    def test_no_root_reports_the_actual_path_instead_of_picking_a_function(self):
        self.file.write_text(
            'import hug\n@hug.page("/help")\ndef guide(): return hug.text("Help")\n'
            "def double(n: int): return n * 2\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [HUG, "ui", "--web", "--no-open", self.target],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 2, result)
        self.assertIn('@hug.page("/")', result.stderr)
        self.assertIn(str(self.file), result.stderr)
        self.assertIn("hug ui --web --no-open FILE.py:FUNCTION", result.stderr)
        self.assertNotIn("http://", result.stdout)
        self.assertNotIn("Choose a function", result.stderr)
        # Following the suggested file:function selection opens just that form.
        host = self.launch(f"{self.file}:double")
        status, _, html = request(host)
        self.assertEqual(status, 200)
        self.assertIn('name="n"', html)
        self.assertEqual(request(host, path="/help")[0], 404)

    def test_preview_of_explicit_web_file_still_needs_no_interpreter(self):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def double(n: int): return n * 2\n",
            encoding="utf-8",
        )
        with preview(
            self.root, "ui", "--web", "--preview", "--no-open", self.target
        ) as get:
            status, html = get()
            self.assertEqual(status, 200)
            self.assertIn("Double", html)
            self.assertNotIn("<form", html)
        self.assertFalse((self.root / "imported").exists())
