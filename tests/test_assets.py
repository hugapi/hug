"""Explicit asset roots on the installed website server."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import HUG, server

APP = """import hug

@hug.page("/")
def home():
    return "Asset demo"

@hug.get("/assets-info")
def info():
    return "separate route"

hug.assets("/assets", directory="public")
"""


class AssetTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug assets ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.site = self.root / "site"
        self.public = self.site / "public"
        (self.public / "styles").mkdir(parents=True)
        (self.site / "app.py").write_text(APP, encoding="utf-8")
        (self.site / "private.css").write_bytes(b"outside-root")
        (self.root / "public").mkdir()
        (self.root / "public/site.css").write_bytes(b"wrong-directory")
        self.css = self.public / "site.css"
        self.css.write_bytes(b"body { color: navy }")

    def start(self):
        self.host = self.enterContext(server(self.root, "site/app.py", dev=True))

    def fetch(self, path, *, method="GET", **headers):
        conn = HTTPConnection(self.host, timeout=5)
        try:
            conn.request(method, path, headers=headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_only_the_named_directory_is_public_and_edits_are_immediate(self):
        (self.public / "styles/main palette.css").write_bytes(b"body { color: teal }")
        self.start()
        self.assertIn(b"Asset demo", self.fetch("/")[2])
        self.assertIn(b"separate route", self.fetch("/assets-info")[2])
        status, headers, body = self.fetch("/assets/site.css?v=1")
        self.assertEqual(status, 200)
        self.assertEqual(body, self.css.read_bytes())
        self.assertEqual(headers.get_content_type(), "text/css")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("Cross-Origin-Resource-Policy"), "same-origin")
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertIsNone(headers.get("Set-Cookie"))
        self.assertEqual(
            self.fetch("/assets/styles/main%20palette.css")[2], b"body { color: teal }"
        )
        update = self.public / "replacement.css"
        update.write_bytes(b"body { color: plum }")
        update.replace(self.css)
        self.assertEqual(self.fetch("/assets/site.css")[2], b"body { color: plum }")
        self.css.unlink()
        self.assertEqual(self.fetch("/assets/site.css")[0], 404)

    def test_missing_directories_hidden_files_and_parent_paths(self):
        for name in ["code.py", ".hidden.css", "template.html", "board.sqlite3"]:
            (self.public / name).write_bytes(b"not-public")
        self.start()
        for path in [
            "/assets",
            "/assets/",
            "/assets/styles",
            "/assets/styles/",
            "/assets/missing.css",
            "/public/site.css",
            "/site/app.py",
            "/assets/code.py",
            "/assets/.hidden.css",
            "/assets/template.html",
            "/assets/board.sqlite3",
            "/assets/../private.css",
            "/assets/%2e%2e/private.css",
            "/assets/..%5cprivate.css",
            "/assets/styles/../site.css",
        ]:
            with self.subTest(path=path):
                status, _, body = self.fetch(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"not-public", body)
                self.assertNotIn(b"outside-root", body)

    def test_origin_host_and_method_guards(self):
        self.start()
        path = "/assets/site.css"
        self.assertEqual(self.fetch(path, Origin="https://example.invalid")[0], 403)
        self.assertEqual(self.fetch(path, Host="example.invalid")[0], 403)
        self.assertEqual(self.fetch(path, Origin=f"http://{self.host}")[0], 200)
        self.assertEqual(self.fetch(path, method="POST")[0], 405)
        status, headers, body = self.fetch(path, method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/css")
        self.assertEqual(body, b"")

    def test_route_collision_is_reported_before_serving(self):
        (self.site / "app.py").write_text(
            APP.replace("/assets-info", "/assets/site.css"), encoding="utf-8"
        )
        log = self.root / "stderr"
        with log.open("wb") as errors:
            child = subprocess.Popen(
                [HUG, "dev", "site/app.py"],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                stdout=subprocess.PIPE,
                stderr=errors,
            )
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and child.poll() is None:
                if b"Overlapping asset mount /assets" in log.read_bytes():
                    break
                time.sleep(0.02)
            self.assertIn(b"Overlapping asset mount /assets", log.read_bytes())
        finally:
            if child.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(child.pid)], check=True
                    )
                else:
                    child.terminate()
            output, _ = child.communicate(timeout=5)
        self.assertEqual(output, b"")

    def test_binary_assets_and_per_file_limit(self):
        (self.public / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with (self.public / "large.png").open("wb") as file:
            file.truncate(8 * 1024 * 1024 + 1)
        self.start()
        status, headers, body = self.fetch("/assets/icon.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertEqual(body, b"\x89PNG\r\n\x1a\n")
        status, _, body = self.fetch("/assets/large.png")
        self.assertEqual(status, 413)
        self.assertFalse(body)

    @unittest.skipIf(os.name == "nt", "Symlinks require extra permissions on Windows")
    def test_filesystem_links_and_special_files_never_serve(self):
        self.start()
        (self.public / "direct.css").symlink_to(self.site / "private.css")
        (self.public / "internal.css").symlink_to(self.css)
        (self.public / "linked").symlink_to(self.site)
        (self.public / "hard.css").hardlink_to(self.site / "private.css")
        os.mkfifo(self.public / "pipe.css")
        for name in [
            "direct.css",
            "internal.css",
            "linked/private.css",
            "hard.css",
            "pipe.css",
        ]:
            with self.subTest(name=name):
                self.assertEqual(self.fetch(f"/assets/{name}")[0], 404)


if __name__ == "__main__":
    unittest.main()
