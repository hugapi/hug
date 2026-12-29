"""Installed-wheel website acceptance. All commands run in disposable projects."""

import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


@contextlib.contextmanager
def host(root, *args):
    with subprocess.Popen(
        ["hug", *args],
        cwd=root,
        env={**os.environ, "FIELD_OFFICE_KEY": "trial"},
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            url = next(
                line.strip() for line in proc.stdout if line.startswith("http://")
            )
            yield url
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def files(folder):
    return {
        p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


@unittest.skipUnless(
    sys.platform in ("linux", "darwin")
    and all(
        importlib.util.find_spec(p)
        for p in ("bs4", "markdown", "yaml", "PIL", "jinja2", "pygments")
    ),
    "requires hug[sites] and atomic directory exchange",
)
class Sites(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.out = self.root / "dist"

    def build(self, *args, ok=True):
        result = subprocess.run(
            ["hug", "build", *args],
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr + result.stdout)
        return result.stdout if ok else result.stderr

    def test_inert_plan_and_denials(self):
        self.app.write_text("""import hug
from pathlib import Path
Path("imported").touch()
def guard(request): raise PermissionError
@hug.page("/", provide={"_actor":guard})
def account(*,_actor): return "private-canary"
""")
        self.assertEqual(
            json.loads(self.build(".", "--static", "--plan"))[0]["mode"], "dynamic"
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertIn("guarded", self.build(".", "--static", ok=False))
        self.build(".", "--hybrid")
        self.assertNotIn(
            b"private-canary", b"".join(files(self.out / "public").values())
        )
        for body in (
            "hug.form(send)",
            'open("leak","w")',
            'os.environ["KEY"]',
            "hug.html('<a href=\"/missing\">x</a>')",
        ):
            self.app.write_text(
                f'import hug,os\n@hug.page("/")\ndef home():return {body}\n'
            )
            self.build(".", "--static", ok=False)
        self.assertFalse((self.root / "leak").exists())

    def test_composed_navigation_and_image(self):
        from PIL import Image

        self.app.write_text("""import hug
hug.assets("/public", directory="assets")
hug.site(navigation=[("Home", "/"), ("About", "/about")])
@hug.page("/")
def home(): return hug.column(hug.heading("Welcome"),hug.image("/public/wave.png", alt="A wave"))
@hug.page("/about")
def about(): return "About"
""")
        assets = self.root / "assets"
        assets.mkdir()
        Image.new("RGB", (16, 16), "blue").save(assets / "wave.png")
        (assets / "screen.css").write_text("body{background:url(wave.png)}")
        self.build(".", "--static", "--base-path", "/repo/")
        home = (self.out / "index.html").read_text()
        self.assertIn('href="/repo/about/"', home)
        self.assertIn('src="/repo/public/wave.png"', home)
        self.assertIn(
            "/repo/public/wave.png", (self.out / "public/screen.css").read_text()
        )
        (assets / "screen.css").write_text("body{background:url(missing.png)}")
        self.build(".", "--static", ok=False)

    def test_reviewed_helpers_do_not_override_effects(self):
        self.app.write_text("""import hug
from pathlib import Path
def write_note(): Path("unexpected").touch()
@hug.page("/", static=True)
def home(): return write_note()
""")
        self.build(".", "--hybrid", ok=False)
        self.assertFalse((self.root / "unexpected").exists())
        self.app.write_text("""import hug
@hug.page("/", static=False)
def home():return "only at runtime"
""")
        self.build(".", "--static", ok=False)
        self.build(".", "--hybrid")
        self.assertNotIn(
            b"only at runtime", b"".join(files(self.out / "public").values())
        )

    def test_unresolved_values_stay_private(self):
        (self.root / "settings.py").write_text('API_KEY="canary"\ncustomers=["canary"]')
        (self.root / "priv.csv").write_text("canary")
        for prelude, expr in [
            ("import settings", "settings.API_KEY"),
            (
                "from settings import customers",
                "([customers for customers in []], customers[0])[1]",
            ),
            (
                "from settings import customers",
                "(lambda customers: 0, customers[0])[1]",
            ),
            (
                "from settings import customers",
                "[customers for customers in customers][0]",
            ),
            ("from settings import customers as str", "str[0]"),
            ("from settings import customers as len", "len[0]"),
            (
                "customers=[]\ntry:\n from settings import customers\nexcept ImportError: pass",
                "customers[0]",
            ),
            ("customers=[]\nfrom settings import *", "customers[0]"),
            ('rows=[];rows+=list(open("priv.csv"))', "rows[0]"),
            ('rows=[];rows.extend(open("priv.csv"))', "rows[0]"),
            ('info={};info["home"]=os.getenv("HOME")', 'info["home"]'),
            ('label="";label,other=os.getenv("HOME"),1', "label"),
            ('label=""\nif (label:=os.getenv("HOME")):pass', "label"),
            (
                'label=""\ndef load():\n global label\n label=os.getenv("HOME")\nload()',
                "label",
            ),
            ('class Config: support:str=os.getenv("HOME")', "Config.support"),
            (
                'class Settings(dict): pass\ncfg=Settings(home=os.getenv("HOME"))',
                'cfg["home"]',
            ),
            (
                'def load(cls):return os.getenv("HOME")\n@load\nclass Settings:pass',
                "Settings",
            ),
            ("from settings import customers", "customers[0]"),
            ('with open("priv.csv") as f: rows=list(f)', "rows[0]"),
            ('if True: X=os.getenv("HOME")', "X"),
        ]:
            self.app.write_text(
                f'import hug,os\n{prelude}\n@hug.page("/")\ndef home(): return hug.text({expr})'
            )
            self.assertEqual(
                json.loads(self.build(".", "--static", "--plan"))[0]["mode"], "dynamic"
            )
            self.build(".", "--static", ok=False)
            self.assertFalse(self.out.exists())

    def test_project_environment_is_not_source(self):
        import sysconfig
        import venv

        shutil.copytree(ROOT / "examples/field_notes", self.root, dirs_exist_ok=True)
        env = self.root / ".venv"
        venv.EnvBuilder(with_pip=False).create(env)
        # Mirror the installed environment without downloading any packages.
        target = next((env / "lib").glob("python*/site-packages"))
        target.rmdir()
        target.symlink_to(sysconfig.get_path("purelib"), target_is_directory=True)
        cli = env / "bin/hug"
        shutil.copy2(shutil.which("hug"), cli)
        for mode in ("--static", "--hybrid"):
            subprocess.run(
                [cli, "build", ".", mode], cwd=self.root, check=True, timeout=30
            )
            self.assertFalse(any(".venv" in path.parts for path in self.out.rglob("*")))
        self.assertTrue((self.out / "public/posts/tides/index.html").exists())

    def test_mutable_state_is_not_frozen(self):
        (self.root / "settings.py").write_text(
            'API_KEY="canary"\ndef load(rows):\n rows.append(API_KEY)\n return lambda fn:fn'
        )
        for prelude, expr in (
            (
                "from settings import load\nrows=[]\n@load(rows)\ndef other():pass",
                "hug.text(rows[0])",
            ),
            (
                "from settings import load\nrows=[]\ndef other(x=load(rows)):pass",
                "hug.text(rows[0])",
            ),
            ("from settings import API_KEY", 'hug.link("Join", API_KEY)'),
            (
                'visits={"n":0}\n@hug.post("/visit")\ndef visit(): visits["n"]+=1',
                'hug.text(str(visits["n"]))',
            ),
        ):
            self.app.write_text(
                f'import hug\n{prelude}\n@hug.page("/")\ndef home():return {expr}'
            )
            self.assertEqual(
                json.loads(self.build(".", "--static", "--plan"))[-1]["mode"], "dynamic"
            )
            self.build(".", "--static", ok=False)
        self.app.write_text("""import hug
notes=[]
@hug.page("/")
def home(): return hug.column(hug.heading("Notes"), *[hug.text(n) for n in notes])
@hug.post("/n")
def add(text:str):
    notes.append(text)
    return "ok"
""")
        self.build(".", "--hybrid")
        self.assertFalse((self.out / "public/index.html").exists())
        with (
            host(self.root, "serve", "dist") as url,
            contextlib.closing(HTTPConnection(urlsplit(url).netloc, timeout=5)) as conn,
        ):
            conn.request(
                "POST",
                "/n",
                "text=Moonrise",
                {"Content-Type": "application/x-www-form-urlencoded"},
            )
            self.assertEqual(conn.getresponse().status, 200)
            conn.request("GET", "/")
            self.assertIn(b"Moonrise", conn.getresponse().read())

    def test_function_scope_and_callable_destination(self):
        self.app.write_text("""import hug
rows=["Sunrise"]
@hug.page("/")
def home():
    out: list = []
    for user in rows:
        if user:
            line = hug.text(user)
            out = [*out, line]
    return hug.column(*out, hug.link("About", about))
@hug.page("/about")
def about():return hug.text("Hello")
""")
        self.build(".", "--static")
        page = (self.out / "index.html").read_text()
        self.assertIn("Sunrise", page)
        self.assertIn('href="/about/"', page)

    def test_local_modules_and_collections(self):
        for name in ("lib", "posts"):
            (self.root / name).mkdir()
        (self.root / "lib/__init__.py").touch()
        (self.root / "lib/outer.py").write_text(
            "def label():\n from .data import value\n return value"
        )
        helper = self.root / "lib/data.py"
        helper.write_text('label="old"')
        post = self.root / "posts/test.md"
        post.write_text("first")
        self.app.write_text("""from pathlib import Path
from lib.outer import label
import hug
notes=hug.collection(Path(__file__).parent/"posts")
@hug.page("/", static=True)
def home():return hug.text(label()+notes[0].body)
""")
        for label, text in (("old", "first"), ("new", "first"), ("new", "last")):
            helper.write_text(f'value="{label}"')
            post.write_text(text)
            self.build(".", "--hybrid")
            self.assertIn(label + text, (self.out / "public/index.html").read_text())
            self.assertTrue((self.out / "backend/lib/data.py").is_file())
        self.build(".", "--hybrid", "--clean", "--output", "fresh")
        self.assertEqual(files(self.out), files(self.root / "fresh"))

    def test_form_destinations_require_the_right_method(self):
        for html in (
            '<form method="post"></form>',
            '<form action="/" method="post"></form>',
            '<form><button formmethod="post">Send</button></form>',
        ):
            self.app.write_text(
                f'import hug\n@hug.page("/")\ndef home(): return hug.html({html!r})'
            )
            self.assertIn("POST handler", self.build(".", "--static", ok=False))
        self.app.write_text("""import hug
@hug.page("/")
def home():return hug.html('<a href="/send">Open</a>')
@hug.post("/send")
def contact():return "received"
""")
        self.assertIn("Broken link", self.build(".", "--hybrid", ok=False))

    def test_dynamic_links_and_state(self):
        self.app.write_text("""import hug
from pathlib import Path
@hug.page("/")
def home():return hug.html('<a href="/hello/bob">Open</a>')
@hug.page("/hello/{name}",static=False)
def greet(name:str):return hug.html('<a href="/">Home</a><form method="post" action="/send"></form>')
@hug.delete("/")
def remove():return "removed"
@hug.post("/send")
def submit(message:str):
    Path(__file__).with_name("saved.txt").write_text(message)
    return True
""")
        self.build(".", "--hybrid", "--base-path", "/repo/")
        for _ in range(2):
            with (
                host(self.root, "serve", "dist") as url,
                contextlib.closing(
                    HTTPConnection(urlsplit(url).netloc, timeout=5)
                ) as conn,
            ):
                conn.request("DELETE", "/repo/")
                self.assertEqual(conn.getresponse().read(), b'"removed"')
                conn.request("GET", "/repo/hello/two%20words")
                response = conn.getresponse().read()
                self.assertIn(b'href="/repo/"', response)
                self.assertIn(b'action="/repo/send"', response)
                conn.request(
                    "POST",
                    "/repo/send",
                    "message=hello",
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                self.assertEqual(conn.getresponse().status, 200)
        self.assertFalse((self.out / "backend/saved.txt").exists())

    def test_generated_and_clean(self):
        shutil.copytree(ROOT / "examples/field_notes", self.root, dirs_exist_ok=True)
        self.build("app.py", "--static", "--base-url", "https://example.org/repo/")
        page = self.out / "posts/tides/index.html"
        self.assertIn("codehilite", page.read_text())
        self.assertIn(
            'href="/repo/posts/tides/"', (self.out / "index.html").read_text()
        )
        self.assertIn(
            "2 reused",
            self.build(".", "--static", "--base-url", "https://example.org/repo/"),
        )
        for name in ("sitemap", "rss", "atom"):
            ElementTree.parse(self.out / (name + ".xml"))
        post = self.root / "content/tides.md"
        post.rename(post.with_name("shore.md"))
        self.build(".", "--static")
        self.assertFalse(page.exists())
        self.assertTrue((self.out / "posts/shore/index.html").exists())
        post.write_text("---\nprivate: true\n---\nconcealed")
        self.build(".", "--static")
        self.assertNotIn(b"concealed", b"".join(files(self.out).values()))
        self.build(".", "--static", "--clean", "--output", "fresh")
        self.assertEqual(files(self.out), files(self.root / "fresh"))
        post.with_name("shore.md").unlink()
        self.build(".", "--static")
        self.assertFalse((self.out / "posts").exists())

    def test_invalidation_and_rollback(self):
        shutil.copytree(ROOT / "examples/blog", self.root, dirs_exist_ok=True)
        self.build(".", "--static")
        old = files(self.out)
        home = self.root / "templates/home.html"
        text = home.read_text()
        home.write_text(text.replace("#note-", "/broken#"))
        self.assertIn("Broken link", self.build(".", "--static", ok=False))
        self.assertEqual(files(self.out), old)
        home.write_text(text.replace("<h1>", "<h1>New "))
        self.assertIn("1 reused", self.build(".", "--static"))
        (self.root / "site.toml").write_text('theme="/assets/site.css"\nlang="fr"')
        css = self.root / "assets/site.css"
        css.write_text("body{color:navy}")
        self.build(".", "--static")
        self.assertIn('lang="fr"', (self.out / "index.html").read_text())
        self.assertEqual(css.read_bytes(), (self.out / "assets/site.css").read_bytes())
        self.build(".", "--static", "--clean", "--output", "clean")
        self.assertEqual(files(self.out), files(self.root / "clean"))
        css.unlink()
        self.build(".", "--static", ok=False)
        css.symlink_to(self.root / "blog.py")
        self.build(".", "--static", ok=False)
        (self.out / "stale").touch()
        self.assertIn("Stale", self.build(".", "--static", ok=False))

    def test_typed_and_conflicting_paths(self):
        for value in ("[7,7]", '["bad"]', '["../x"]', '["%2e%2e"]', "[7]"):
            self.app.write_text(f"""import hug
def posts():return {value}
@hug.page("/books/{{number}}", generate=posts)
def detail(number:int):return hug.heading(str(number+1))
""")
            self.build(".", "--static", ok=value == "[7]")
        self.assertIn(">8<", (self.out / "books/7/index.html").read_text())

    def test_hybrid_http(self):
        shutil.copytree(ROOT / "examples/hybrid", self.root, dirs_exist_ok=True)
        self.build(".", "--static", ok=False)
        self.build(".", "--hybrid", "--base-path", "/repo/")
        for target, prefix in (("dist", "/repo"), (".", "")):
            with host(self.root, "serve", target) as url:

                def request(method, path, headers=None, body=None, prefix=prefix):
                    with contextlib.closing(
                        HTTPConnection(urlsplit(url).netloc, timeout=5)
                    ) as conn:
                        conn.request(method, prefix + path, body, headers or {})
                        reply = conn.getresponse()
                        return reply.status, reply.read()

                self.assertIn(b"Field office", request("GET", "/")[1])
                self.assertEqual(request("GET", "/contact")[0], 405)
                self.assertEqual(request("DELETE", "/account")[0], 405)
                self.assertEqual(request("GET", "/account")[0], 403)
                self.assertIn(
                    b"Field editor",
                    request("GET", "/account", {"Authorization": "Bearer trial"})[1],
                )
                self.assertEqual(
                    request(
                        "POST",
                        "/contact",
                        {"Content-Type": "application/x-www-form-urlencoded"},
                        "message=hello",
                    ),
                    (200, b'{"received":5}'),
                )
                for path in (
                    "/backend/app.py",
                    "/routes.json",
                    "/../backend/app.py",
                    "/app.py",
                ):
                    self.assertEqual(request("GET", path)[0], 404)
