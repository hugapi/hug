"""Registration evidence and request behavior are separate review tasks."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

APP = """
import hug
from pathlib import Path

def _account_gate(request):
    Path("called").touch()
    raise PermissionError("provider-marker")

def _resource(request):
    Path("called").touch()
    return "private-marker"

@hug.get("/items", provide={"_actor": _account_gate})
def items(*, _actor) -> int:
    Path("called").touch()
    return 1
"""
RESOURCE = APP.replace('"_actor": _account_gate', '"_context": _resource').replace(
    "*, _actor", "*, _context"
)
PRIVATE = (
    "_actor",
    "_context",
    "_account_gate",
    "_resource",
    "provider-marker",
    "private-marker",
)


class ActorDiff(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def export(self, source, *selected):
        (self.root / "app.py").write_text(source, encoding="utf-8")
        run = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", *selected, "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            check=True,
            text=True,
            timeout=15,
        )
        for marker in PRIVATE:
            self.assertNotIn(marker, run.stdout + run.stderr)
        self.assertFalse((self.root / "called").exists())
        return json.loads(run.stdout)

    def changes(self, old, new, *, status=1, strict=True):
        for name, data in [("before", old), ("after", new)]:
            (self.root / name).write_text(json.dumps(data), encoding="utf-8")
        run = subprocess.run(
            [
                HUG,
                "diff",
                "--json",
                "before",
                "after",
                *(["--strict"] if strict else []),
            ],
            cwd=self.root,
            env=dict(os.environ, PATH="", HUG_PYTHON="unavailable"),
            capture_output=True,
            check=False,
            text=True,
            timeout=15,
        )
        self.assertEqual(run.returncode, status, run)
        for marker in PRIVATE:
            self.assertNotIn(marker, run.stdout + run.stderr)
        if status == 2:
            self.assertFalse(run.stdout)
            self.assertIn("Invalid runtime snapshot", run.stderr)
            return None
        return json.loads(run.stdout)["changes"]

    def test_declaration_is_per_registration_and_never_runs_the_provider(self):
        source = (
            APP
            + """
from typing import Iterator

@hug.ui("/cost", provide={"_actor": _account_gate})
def quote(*, _actor) -> int:
    raise AssertionError

@hug.page("/home", provide={"_actor": _account_gate})
def home(*, _actor):
    raise AssertionError

@hug.stream("/feed", provide={"_actor": _account_gate})
def feed(*, _actor) -> Iterator[int]:
    yield 2

@hug.post("/write", provide={"_context": _resource, "_actor": _account_gate})
def write(*, _context, _actor) -> bool:
    return True

@hug.cli()
def run() -> int:
    return 0
"""
        )
        snapshot = self.export(source)
        self.assertEqual(
            {b["kind"]: (b["providers"], b["actor"]) for b in snapshot["bindings"]},
            {
                "get": (1, True),
                "ui": (1, True),
                "page": (1, True),
                "stream": (1, True),
                "post": (2, True),
                "cli": (0, False),
            },
        )
        changes = self.changes(snapshot, snapshot)
        self.assertEqual(
            {c["binding"]["kind"] for c in changes if c["kind"] == "providers_unknown"},
            {"get", "ui", "page", "stream", "post"},
        )

    def test_count_preserving_role_change_requires_review_in_both_directions(self):
        old = self.export(APP)
        new = self.export(RESOURCE)
        for snapshot, expected in [(old, True), (new, False)]:
            (binding,) = snapshot["bindings"]
            self.assertIs(binding["actor"], expected)
            self.assertEqual(binding["providers"], 1)
        (change,) = self.changes(old, new)
        self.assertEqual(change["kind"], "actor_removed")
        self.assertTrue(change["review"])
        self.assertEqual([change], self.changes(old, new, status=0, strict=False))
        (reverse,) = self.changes(new, old)
        self.assertEqual(reverse["kind"], "actor_added")
        for source, status in [(APP, 403), (RESOURCE, 200)]:
            (self.root / "app.py").write_text(source, encoding="utf-8")
            with server(self.root, "app.py", dev=True) as host:
                self.assertEqual(api_request(host, "/items")[0], status)

    def test_private_implementation_and_unbound_defaults_never_become_evidence(self):
        old = self.export(APP, "items")
        new = self.export(
            APP.replace('"_actor": _account_gate', '"_actor": _resource'), "items"
        )
        self.assertEqual(old, new)
        (change,) = self.changes(old, new)
        self.assertEqual(change["kind"], "providers_unknown")
        self.assertIn("actor binding retained", change["message"])
        defaulted = self.export(
            APP.replace(', provide={"_actor": _account_gate}', "").replace(
                "*, _actor", "*, _actor='private-marker'"
            ),
            "items",
        )
        self.assertIs(defaulted["bindings"][0]["actor"], False)
        (change,) = self.changes(old, defaulted)
        self.assertEqual(change["kind"], "providers_removed")
        self.assertIn("actor binding removed", change["message"])

    def test_count_cannot_mask_actor_removal_and_additional_resources(self):
        both = RESOURCE.replace(
            '"_context": _resource', '"_context": _resource, "_store": _resource'
        ).replace("*, _context", "*, _context, _store")
        (change,) = self.changes(self.export(APP), self.export(both))
        self.assertEqual(change["kind"], "providers_added")
        self.assertIn("actor binding removed", change["message"])

    def test_legacy_count_only_evidence_stays_unresolved_including_removal(self):
        current = self.export(APP)
        item = current["bindings"][0].copy()
        del item["actor"]
        previous = current | {"bindings": [item]}
        for old, new in [
            (previous, current),
            (current, previous),
            (previous, previous),
        ]:
            (change,) = self.changes(old, new)
            self.assertTrue(change["review"])
            self.assertIn("actor binding unknown", change["message"])
        (change,) = self.changes(previous, current | {"bindings": []})
        self.assertTrue(change["review"])
        unbound = previous | {"bindings": [item | {"providers": 0}]}
        self.assertEqual(self.changes(unbound, unbound, status=0), [])

    def test_invalid_and_contradictory_evidence_is_refused(self):
        current = self.export(APP)
        item = current["bindings"][0]
        for bad in [
            {"actor": None},
            {"actor": 1},
            {"actor": "private-marker"},
            {"actor": {"provider": "private-marker"}},
            {"providers": 0},
            {"kind": "ui", "actor": False},
            {"kind": "ui", "providers": 2},
            {"kind": "cli", "name": "items", "actor": True, "providers": 0},
        ]:
            with self.subTest(bad=bad):
                self.changes(current, current | {"bindings": [item | bad]}, status=2)

    def test_mounted_cli_provider_is_explicit_review_evidence(self):
        snapshot = self.export(
            APP.replace('@hug.get("/items",', 'app = hug.Group()\n@app.cli("items",')
            + "\nhug.mount(app)\n"
        )
        self.assertTrue(snapshot["bindings"][0]["actor"])
        self.assertTrue(self.changes(snapshot, snapshot)[0]["review"])
