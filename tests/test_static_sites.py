"""Installed-wheel website acceptance. All commands run in disposable projects."""

import contextlib
import json
import os
import shutil
import subprocess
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
