"""An installation is public metadata, independent of an application session."""

import json
import struct
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import server

PAGE = """
import hug
from pathlib import Path
@hug.page("/")
def home():
    Path("visited").touch()
    return hug.heading("Private contents")
"""


def get(host, path, **headers):
    client = HTTPConnection(host, timeout=4)
    try:
        client.request("GET", path, headers=headers)
        response = client.getresponse()
        return response.status, response.headers, response.read()
    finally:
        client.close()


class Install(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def start(self, declaration):
        (self.root / "app.py").write_text(PAGE + declaration)
        return self.enterContext(server(self.root, "app.py", dev=True))

    def test_public_manifest_without_page_or_worker(self):
        host = self.start(
            'hug.pwa("Pottery & clay", short_name="Clay", theme_color="#125656")'
        )
        url = "/hug-pwa/app.webmanifest"
        status, headers, body = get(host, url)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/manifest+json")
        self.assertNotIn("Set-Cookie", headers)
        manifest = json.loads(body)
        self.assertEqual(manifest["name"], "Pottery & clay")
        self.assertEqual(manifest["short_name"], "Clay")
        for key in ("scope", "id", "start_url"):
            self.assertEqual(manifest[key], "/")
        for width, icon in zip((192, 512), manifest["icons"], strict=True):
            status, headers, png = get(host, icon["src"])
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), "image/png")
            self.assertEqual(struct.unpack(">II", png[16:24]), (width, width))
        self.assertEqual(get(host, url, Origin="https://elsewhere.test")[0], 403)
        self.assertEqual(get(host, "/hug-pwa/offline.js")[0], 404)
        self.assertFalse((self.root / "visited").exists())
        status, headers, html = get(host, "/")
        self.assertEqual(status, 200)
        self.assertIn(b'rel="manifest"', html)
        self.assertIn(b"#125656", html)
        self.assertNotIn(b"serviceWorker", html)
        self.assertIn("manifest-src 'self'", headers["Content-Security-Policy"])
        self.assertTrue((self.root / "visited").exists())

    def test_no_implicit_installation(self):
        host = self.start("")
        self.assertNotIn(b'rel="manifest"', get(host, "/")[2])
        self.assertEqual(get(host, "/hug-pwa/app.webmanifest")[0], 404)

    def test_invalid_options(self):
        import hug

        for options in (
            {"name": ""},
            {"name": "App", "theme_color": "#ff001<"},
            {"name": "App", "offline": 1},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                hug.pwa(**options)

    def test_reject_collision(self):
        with self.assertRaisesRegex(RuntimeError, "reserves /hug-pwa"):
            self.start(
                'hug.pwa("App")\n@hug.get("/hug-pwa/icon")\ndef icon(): return 1'
            )
