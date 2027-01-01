"""Stream registration and offline review use the public contract of each item."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._registry import bindings

import hug
from test_registry import app
from test_runtime import HUG

APP = """
from collections.abc import Iterator, AsyncIterator
from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Event:
    title: str
    owner: str
    _secret: str

def actor(request):
    Path("provider").touch()
    return "hidden-value"

@hug.stream("/events", include=["title"], provide={"_actor": actor})
def events(limit: int = 10, *, _actor) -> Iterator[Event]:
    Path("iterated").touch()
    yield Event("x", _actor, "hidden-value")
"""


class StreamDiffTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_get_conflicts_but_post_and_direct_python_are_independent(self):
        self.assertIn("stream", hug.__all__)
        for other in ["get", "page", "ui", "stream"]:
            for first, second in [("stream", other), (other, "stream")]:
                with (
                    self.subTest(first=first, second=second),
                    self.assertRaisesRegex(
                        ValueError, "Duplicate GET /events at lines 2 and 1"
                    ),
                ):
                    app(
                        f'@hug.{second}("/events")\n@hug.{first}("/events")\ndef events(): pass'
                    )
        module = app("""
@hug.stream("/events")
def events():
    yield 42
@hug.post("/events")
def publish():
    return True
""")
        stream, post = bindings(module)
        self.assertIs(stream.function, module.events)
        self.assertEqual((stream.kind, post.kind), ("stream", "post"))
        self.assertEqual(list(module.events()), [42])
        with self.assertRaises(ValueError):
            hug.stream("/events", include=["_secret"])
        with self.assertRaises(ValueError):
            hug.stream("/events", provide={"actor": lambda request: None})

    def inspect(self, source, *, text=False):
        (self.root / "app.py").write_text(source)
        response = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", *([] if text else ["--json"])],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(response.returncode, 0, response)
        self.assertFalse((self.root / "provider").exists())
        self.assertFalse((self.root / "iterated").exists())
        for private in ["_actor", "_secret", "hidden-value"]:
            self.assertNotIn(private, response.stdout + response.stderr)
        return response.stdout if text else json.loads(response.stdout)

    def diff(self, old, new, status):
        for name, data in [("before", old), ("after", new)]:
            (self.root / name).write_text(json.dumps(data))
        result = subprocess.run(
            [
                os.environ.get("HUG_BIN", HUG),
                "diff",
                "--json",
                "--strict",
                "before",
                "after",
            ],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="missing", PATH=""),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        if status == 2:
            self.assertIn("Invalid runtime snapshot", result.stderr)
            return None
        return json.loads(result.stdout)["changes"]

    def test_post_stream_review(self):
        source = APP.replace(
            '"/events",', '"/events", method="POST", max_body_size=4096,'
        )
        snapshot = self.inspect(source)
        binding = snapshot["bindings"][0]
        self.assertEqual(binding["kind"], "stream_post")
        self.assertEqual(binding["max_body_size"], 4096)
        self.diff(snapshot, snapshot, 1)  # provider implementation requires review

    def test_format_is_explicit_and_reviewable(self):
        for register in (hug.stream, hug.Group().stream):
            for invalid in ("SSE", "json", None, []):
                with self.assertRaisesRegex(ValueError, "format='sse'"):
                    register("/events", format=invalid)
        source = APP.replace('"/events",', '"/events", format="sse",')
        self.assertIn("GET (SSE) /events", self.inspect(source, text=True))
        old, new = self.inspect(APP), self.inspect(source)
        self.assertEqual(old["bindings"][0].pop("stream_format"), "ndjson")
        self.assertEqual(new["bindings"][0]["stream_format"], "sse")
        changes = self.diff(old, new, 1)
        self.assertIn("stream_format", [c["kind"] for c in changes if c["review"]])
        new["bindings"][0]["stream_format"] = "other"
        self.diff(old, new, 2)

    def test_sse_metadata_and_keepalives_preserve_the_item_projection(self):
        source = APP.replace('"/events",', '"/events", format="sse",')
        rich = source.replace('format="sse"', 'format="sse", heartbeat=15').replace(
            "Iterator[Event]", "Iterator[hug.ServerSentEvent[Event]]"
        )
        plain, events = self.inspect(source), self.inspect(rich)
        self.assertEqual(events["bindings"][0]["output"], ["title"])
        changes = self.diff(plain, events, 1)
        self.assertEqual(
            {c["kind"] for c in changes if c["review"]},
            {"providers_unknown", "sse_metadata", "heartbeat"},
        )

    def test_binary_wire_change_is_reviewable(self):
        source = """
from collections.abc import Iterator
import hug
@hug.stream("/events", format="binary")
def events() -> Iterator[bytes]:
    raise AssertionError("never run while inspecting")
    yield b"x"
"""
        binary = self.inspect(source)
        (stream,) = binary["bindings"]
        self.assertEqual(
            (stream["stream_format"], stream["output_kind"]), ("binary", "bytes")
        )
        self.assertEqual(self.diff(binary, binary, 0), [])
        changes = self.diff(self.inspect(APP), binary, 1)
        self.assertIn("stream_format", [c["kind"] for c in changes if c["review"]])

    def test_project_items_identically_for_sync_and_async_producers(self):
        summary = self.inspect(APP, text=True)
        self.assertIn("GET (NDJSON) /events", summary)
        self.assertIn("Public selection: title", summary)
        self.assertIn("Stream item: record", summary)
        self.assertIn("title   str", summary)
        self.assertNotIn("owner   str", summary)
        old = self.inspect(APP)
        (item,) = old["bindings"]
        self.assertEqual((item["kind"], item["name"]), ("stream", "/events"))
        self.assertEqual((item["output_kind"], item["output"]), ("record", ["title"]))
        self.assertEqual(item["providers"], 1)
        self.assertEqual([f["name"] for f in item["inputs"]], ["limit"])
        new = self.inspect(
            APP.replace("def events", "async def events").replace(
                "-> Iterator", "-> AsyncIterator"
            )
        )
        (unknown,) = self.diff(old, new, 1)
        self.assertEqual(unknown["kind"], "providers_unknown")
        self.assertTrue(unknown["review"])

    def test_strict_review_for_provider_removal_and_new_item_field(self):
        old = self.inspect(APP)
        new = self.inspect(
            APP.replace(', provide={"_actor": actor}', "")
            .replace(", *, _actor", "")
            .replace('["title"]', '["title","owner"]')
            .replace('Event("x", _actor', 'Event("x", "user"')
        )
        changes = self.diff(old, new, 1)
        self.assertEqual(
            {(c["kind"], c["field"]) for c in changes},
            {("providers_removed", None), ("output_added", "owner")},
        )
        for change in changes:
            self.assertEqual(change["binding"], {"kind": "stream", "name": "/events"})

    def test_stream_and_json_get_are_distinct_and_cannot_coexist(self):
        snapshot = self.inspect(APP)
        (item,) = snapshot["bindings"]
        get = item | {"kind": "get"}
        self.diff(snapshot, snapshot | {"bindings": [get]}, 2)
        del get["stream_format"]
        changes = self.diff(snapshot, snapshot | {"bindings": [get]}, 1)
        self.assertEqual(
            {c["kind"] for c in changes}, {"binding_removed", "binding_added"}
        )
        self.diff(snapshot, snapshot | {"bindings": [get, item]}, 2)
        post = get | {"kind": "post"}
        changes = self.diff(snapshot, snapshot | {"bindings": [post, item]}, 1)
        self.assertCountEqual(
            [(item["binding"]["kind"], item["kind"]) for item in changes],
            [("post", "binding_added"), ("stream", "providers_unknown")],
        )

    def test_empty_selection_and_scalar_item_are_distinct(self):
        empty = self.inspect(APP.replace('["title"]', "[]"))
        scalar = self.inspect(
            APP.replace(', include=["title"]', "")
            .replace("Iterator[Event]", "Iterator[int]")
            .replace('yield Event("x", _actor, "hidden-value")', "yield limit")
        )
        for snapshot, expected in [(empty, "record"), (scalar, "int")]:
            (item,) = snapshot["bindings"]
            self.assertEqual(item["output_kind"], expected)
            self.assertEqual(item["output"], [])
        self.assertCountEqual(
            [change["kind"] for change in self.diff(empty, scalar, 1)],
            ["output_kind", "providers_unknown"],
        )
