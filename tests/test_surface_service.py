"""Installed-wheel checks for the private Linux route transport."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug.surface import service, worker
from hug.surface.distribution import build

SOURCE = """
import os
from pathlib import Path
import hug
print("IMPORT DIAGNOSTIC")
Path("imports").open("a").write("I")
routes = hug.Group()

def actor(request):
    if request.authorization != "Bearer approved":
        raise PermissionError
    return "reader"

@routes.get("/api/private", provide={"_actor": actor})
def private(_actor):
    raise AssertionError("Never authorized on this pipe")

@routes.post("/api/create")
def create(count: int):
    os.write(1,b"native diagnostic\\n")
    print("Private application message")
    with Path("calls").open("a") as log:
        log.write("C")
    if count < 0:
        return hug.Response({"detail":"sensitive!"},status=400)
    if count == 0:
        return hug.Response(None,status=204)
    if count == 13:
        raise RuntimeError("sensitive!")
    return {"count":count}

@routes.get("/api/read")
async def read():
    return {"value":len(Path("calls").read_text())}

@routes.get("/api/large")
def large():
    return {"value":"x"*20000}

@routes.get("/api/omitted")
def omitted():
    Path("wrong").touch()
    return {"value":1}
"""

GET = ["/api/read", "/api/private", "/api/large", "/api/unknown"]
POST = ["/api/create"]


@unittest.skipUnless(sys.platform == "linux", "Linux Flutter service")
class LocalRoutes(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Private API "))
        )
        self.source = self.root / "source.py"
        self.source.write_text(SOURCE)
        self.args = {
            "target": f"{self.source}:routes",
            "runtime": self.root / "runtime",
            "wheels": [
                self.root / f"{n}-1-py3-none-any.whl"
                for n in ("hug", "hug_cli", "hug_storage", "hug_tui", "hug_dev")
            ],
            "actions": set(POST),
            "feeds": set(GET),
            "trusted_actions": POST,
            "trusted_feeds": GET,
        }
        self.state = self.root / "data/hug/services/org.example.client/1"

    def test_inert_selection_and_grant_refusals(self):
        for option in [
            {"target": "app.py"},
            {"target": f"{self.source}:_internal"},
            {"runtime": None},
            {"wheels": []},
            {"trusted_actions": []},
            {"trusted_actions": POST * 2},
            {"trusted_actions": ["https://example.com/api/create"]},
            {"trusted_actions": GET, "trusted_feeds": POST},
            {"trusted_feeds": GET[:-1]},
            {
                "actions": set(),
                "feeds": set(),
                "trusted_actions": [],
                "trusted_feeds": [],
            },
        ]:
            with self.subTest(option=option), self.assertRaises(ValueError):
                service.review(**{**self.args, **option})
        for platform in ["ios", "android", "web", "macos", "windows"]:
            with self.assertRaisesRegex(ValueError, "Linux"):
                build(self.root, platform, service=f"{self.source}:routes")
        self.source.write_text("# coding: latin-1\nlabel = 'Café'\n")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            service.review(**self.args)
        self.source.write_text("raise RuntimeError('Never load')\n")
        document, grants = service.review(**self.args)
        self.assertEqual(document, self.source.read_text())
        self.assertEqual(grants, {"group": "routes", "POST": POST, "GET": sorted(GET)})
        self.assertFalse(self.state.exists())

    def exchange(self, frames):
        service_dir = self.root / "hug-service"
        service_dir.mkdir()
        (self.root / ".surface").write_text("org.example.client\n1\n")
        source, grants = service.review(**self.args)
        (service_dir / "routes.json").write_text(json.dumps(grants))
        (service_dir / "app.py").write_text(source)
        script = service_dir / "worker.py"
        script.write_bytes(Path(worker.__file__).read_bytes())
        result = subprocess.run(
            [sys.executable, "-IB", script],
            check=True,
            cwd=self.root,
            env={"HOME": str(self.root), "XDG_DATA_HOME": str(self.root / "data")},
            input=b"".join(json.dumps(f).encode() + b"\n" for f in frames),
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.stderr, b"")
        self.assertNotIn(b"sensitive", result.stdout)
        lines = result.stdout.splitlines()
        self.events = [line for line in lines if line in (b"starting", b"ready")]
        return [json.loads(line) for line in lines if line not in self.events]

    def test_startup_failure_requires_explicit_recovery(self):
        self.source.write_text(SOURCE + "\nraise SystemExit('sensitive')\n")
        frames = [["GET", "/api/read", None]] * 3 + [
            ["POST", "/api/create", {"count": 1}]
        ]
        self.assertEqual(self.exchange(frames), [[0, None]] * 4)
        self.assertEqual(self.events, [b"starting"])
        self.assertEqual((self.state / "imports").read_text(), "I")
        self.assertFalse((self.state / "calls").exists())

    def test_denial_before_import(self):
        self.assertEqual(
            self.exchange(
                [
                    ["POST", "/api/read", {}],
                    ["GET", "/api/create", None],
                    ["GET", "/api/read", {}],
                    ["GET", "/api/omitted", None],
                    ["POST", "/api/create", None],
                    ["GET", "/api/read?leak", None],
                ]
            ),
            [[403, None]] * 6,
        )
        self.assertEqual(self.events, [])
        self.assertFalse((self.state / "imports").exists())

    def test_authority_errors_and_one_lifecycle(self):
        result = self.exchange(
            [
                ["POST", "/api/create", {"count": "oops"}],
                ["POST", "/api/create", {"count": 3}],
                ["POST", "/api/create", {"count": 0}],
                ["POST", "/api/create", {"count": -1}],
                ["POST", "/api/create", {"count": 13}],
                ["GET", "/api/omitted", None],
                ["GET", "/api/private", None],
                ["GET", "/api/unknown", None],
                ["GET", "/api/large", None],
                ["GET", "/api/read", None],
            ]
        )
        self.assertEqual(
            result,
            [
                [400, None],
                [200, {"count": 3}],
                [204, None],
                [400, None],
                [500, None],
                [403, None],
                [403, None],
                [404, None],
                [502, None],
                [200, {"value": 4}],
            ],
        )
        self.assertEqual((self.state / "imports").read_text(), "I")
        self.assertEqual(self.events, [b"starting", b"ready"])
        self.assertEqual((self.state / "calls").read_text(), "CCCC")
        self.assertFalse((self.state / "wrong").exists())
        self.assertFalse(self.state.stat().st_mode & 0o077)
