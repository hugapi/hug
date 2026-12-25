"""Check changes to public mount declarations against the installed server."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, request, server

APP = """
import hug
from pathlib import Path

@hug.get("/ok")
def ok() -> bool:
    Path("called").touch()
    return True
"""


class AssetDiff(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "site" / "app.py"
        self.app.parent.mkdir()
        for folder in ("public", "new theme/css", "unlisted+name"):
            root = self.app.parent / folder
            root.mkdir(parents=True)
            (root / "site.css").write_text(f"/* content-canary {folder} */")

    def export(self, *mounts, selected=False):
        source = APP + "".join(
            f"hug.assets({prefix!r}, directory={directory!r})\n"
            for prefix, directory in mounts
        )
        self.app.write_text(source, encoding="utf-8")
        args = [HUG, "inspect", "--runtime", "site/app.py"]
        if selected:
            args.append("ok")
        data = subprocess.check_output(
            [*args, "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=15,
            text=True,
        )
        self.assertNotIn("content-canary", data)
        self.assertNotIn(self.root.name, data)
        self.assertFalse((self.root / "called").exists())
        return json.loads(data)

    def compare(self, old, new, status, *, text=False):
        for name, snapshot in (("old", old), ("new", new)):
            (self.root / name).write_text(json.dumps(snapshot))
        args = [HUG, "diff", "--strict", "old", "new"]
        result = subprocess.run(
            args if text else [*args, "--json"],
            cwd=self.root,
            env=dict(os.environ, PATH="", HUG_PYTHON="missing"),
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("new theme", result.stdout + result.stderr)
        self.assertNotIn("private-canary", result.stdout + result.stderr)
        if status == 2:
            self.assertFalse(result.stdout)
            self.assertIn("Invalid runtime snapshot", result.stderr)
            return None
        if text:
            return result.stdout
        report = json.loads(result.stdout)
        self.assertEqual(report["review"], status == 1)
        return report["changes"]

    def test_publication_change_matches_http_and_omits_contents(self):
        def fetch():
            with server(self.root, "site/app.py", dev=True) as host:
                status, _, body = request(host, path="/assets/site.css")
                return status, body

        before = self.export()
        self.assertEqual(before["assets"], [])
        self.assertEqual(fetch()[0], 404)
        first = self.export(("/assets", "public"))
        self.assertEqual(fetch(), (200, "/* content-canary public */"))
        second = self.export(("/assets", "new theme/css"))
        self.assertEqual(second["assets"], [["/assets", "new theme/css"]])
        self.assertEqual(fetch(), (200, "/* content-canary new theme/css */"))
        for left, right, kind in (
            (before, first, "asset_added"),
            (first, second, "asset_directory"),
            (second, before, "asset_removed"),
        ):
            (change,) = self.compare(left, right, 1)
            self.assertEqual(change["kind"], kind)
            self.assertEqual(change["binding"], {"kind": "assets", "name": "/assets"})
            self.assertIn("ASSETS /assets", self.compare(left, right, 1, text=True))

    def test_only_mount_identity_matters_with_matching_scope(self):
        a = ("/assets", "public")
        b = ("/assets-other", "new theme/css")
        both = self.export(b, a)
        self.assertEqual(both, self.export(a, b))
        self.assertEqual(self.compare(both, both, 0), [])
        selected = self.export(a, selected=True)
        self.assertNotIn("assets", selected)
        self.assertEqual(selected, self.export(b, selected=True))
        self.assertEqual(self.compare(selected, selected, 0), [])
        self.assertEqual(self.compare(both, selected, 1)[0]["kind"], "unknown")

    def test_unavailable_directory_and_historical_evidence_require_review(self):
        opaque = self.export(("/assets", "unlisted+name"))
        self.assertEqual(opaque["assets"], [["/assets", None]])
        empty = self.export()
        old = empty.copy()
        old.pop("assets")
        for left, right in [(opaque, opaque), (old, empty), (empty, old), (old, old)]:
            (change,) = self.compare(left, right, 1)
            self.assertEqual(change["kind"], "unknown")

    def test_snapshot_labels_are_checked_offline(self):
        original = self.export()
        for assets in (
            None,
            {},
            ["oops"],
            [["/assets"]],
            [["/ok", "public"]],
            [["/assets", "public"], ["/assets", "other"]],
            [["/assets", "public"], ["/assets/icons", "other"]],
            [["/private-canary\x1b", "public"]],
            [["/../private-canary", "public"]],
            [["/assets", "/private-canary"]],
            [["/assets", "C:/private-canary"]],
            [["/assets", "../private-canary"]],
            [["/assets", "private-canary\u202e"]],
        ):
            with self.subTest(value=assets):
                self.compare(original, original | {"assets": assets}, 2)
        self.compare(original, original | {"selection": "ok"}, 2)
