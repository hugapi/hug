"""Exercise a native docs preview and the Python front end to static export."""

import os
import subprocess
import sysconfig
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import hug

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")


class ProjectDocs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "file.py"
        self.source.write_text(
            "raise RuntimeError('never import')\n"
            "def quote(weight: int): return weight\n"
        )
        (self.root / "README.md").write_text(
            "# Shipping\nWeigh the package in kilograms.\n"
        )

    def test_python_uses_same_exporter(self):
        site = hug.docs.build(self.root, output=self.root / "api")
        subprocess.run(
            [HUG, "docs", ".", "--build", "cli"],
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=10,
        )

        def snapshot(root):
            return {
                p.relative_to(root): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file()
            }

        self.assertEqual(snapshot(site), snapshot(self.root / "cli"))
        self.assertIn("kilograms", (site / "index.html").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "already exists"):
            hug.docs.build(self.root, output=site)

    def test_preview_keeps_last_good_page(self):
        with subprocess.Popen(
            [HUG, "docs", ".", "--no-open"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="missing", PATH=""),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as child:
            try:
                lines = []
                reader = Thread(
                    target=lambda: lines.append(child.stdout.readline()), daemon=True
                )
                reader.start()
                reader.join(10)
                self.assertTrue(lines)
                host = urlsplit(lines[0].strip()).netloc

                def get(path, **headers):
                    conn = HTTPConnection(host, timeout=5)
                    try:
                        conn.request("GET", path, headers=headers)
                        r = conn.getresponse()
                        return r.status, r.read().decode()
                    finally:
                        conn.close()

                reference = "/reference/file/quote/"
                self.assertIn("weight", get(reference)[1])
                self.assertEqual(get("/file.py")[0], 404)
                self.assertEqual(get("/", Host="example.org")[0], 403)
                self.assertEqual(get("/_hug/search.js")[0], 200)
                self.source.write_text("def quote(\n")
                status, page = get(reference)
                self.assertEqual(status, 200)
                self.assertIn("weight", page)
                self.assertIn('id="hug-stale"', page)
                self.source.write_text("def quote(grams: int): return grams\n")
                page = get(reference)[1]
                self.assertIn("grams", page)
                self.assertNotIn('id="hug-stale"', page)
            finally:
                if child.poll() is None:
                    child.terminate()
                child.communicate(timeout=5)
