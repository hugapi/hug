"""Run with the installed core via python -IB flutter/test_visual_runtime.py."""

import json
import tempfile
import unittest
from contextlib import chdir
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from hug import _worker

spec = spec_from_file_location("runtime", Path(__file__).with_name("runtime.py"))
runtime = module_from_spec(spec)
spec.loader.exec_module(runtime)

ACTIVITIES = '''\
"""Fictional rehearsal data. Copy this file into a new disposable directory."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Activity:
    title: str
    author: str
    timestamp: datetime = field(default_factory=datetime.now, init=False)
    _internal: str = field(default="private-example", init=False)


_activities: list[Activity] = []


def create_activity(activity: Activity):
    _activities.append(activity)


def activities() -> list[Activity]:
    return _activities


def export_activity(title: str) -> str:
    return title.upper()
'''
HISTORY = "activities.py:activities"
VIEW = {
    "narrow": {"kind": "cards", "title": "title", "subtitle": "author"},
    "wide": {"kind": "table", "fields": ["timestamp", "title"]},
}
READ = {"action": "read", "id": "activities"}


class VisualModule(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.path = Path("activities.py")
        self.path.write_text(ACTIVITIES, encoding="utf-8")
        Path("hug.layout.toml").write_text(
            """
[modules."activities.py"]
hidden = ["activities.py:export_activity"]

[visual."activities.py"]
version = 1
blocks = [
  { kind = "heading", text = "Workshop", id = "headline" },
  { kind = "tool", target = "activities.py:export_activity", id = "hidden" },
  { kind = "text", text = "Most recent first", id = "caption" },
  { kind = "tool", target = "activities.py:activities", id = "tool_42" },
  { kind = "spacer", id = "gap" },
]
[visual."activities.py".results."activities.py:activities"]
narrow = { kind = "cards", title = "title", subtitle = "author" }
wide = { kind = "table", fields = ["timestamp", "title"] }
""",
            encoding="utf-8",
        )

    def open(self, layout="grid"):
        path, names, text, settings = runtime.select(".")
        settings["layout"] = layout
        session = runtime.Session()
        module = _worker._load(path)
        _worker._async_worker(
            lambda aw: runtime.prepare(session, module, path, names, aw, text, settings)
        )
        return session

    def test_inferred_activity_controls_keep_bindings_and_visibility(self):
        session = self.open()
        nodes = session.respond({"action": "open"})["root"]["children"]
        self.assertEqual(
            [n["kind"] for n in nodes], ["heading", "text", "table", "spacer", "form"]
        )
        table, form = nodes[2], nodes[-1]
        self.assertEqual(table["field_names"], ["title", "author", "timestamp"])
        self.assertEqual(table["presentation"], VIEW)
        self.assertEqual(table["refresh"], "create_activity")
        self.assertEqual(
            [f["name"] for f in form["fields"]], ["activity.title", "activity.author"]
        )
        self.assertIn(
            "error",
            session.respond(
                {"action": "submit", "id": "export_activity", "values": {"title": "x"}}
            ),
        )
        self.assertEqual(session.respond(READ)["rows"], [])
        reply = session.respond(
            {
                "action": "submit",
                "id": "create_activity",
                "values": {"activity.title": "Paint", "activity.author": "Kim"},
            }
        )
        self.assertIn("result", reply)
        (row,) = session.respond(READ)["rows"]
        self.assertEqual(row[:2], ["Paint", "Kim"])
        self.assertTrue(row[2])
        self.assertNotIn("private-example", json.dumps([nodes, row]))

    def test_sidebar_destinations_are_tools_only(self):
        model = self.open("sidebar").root
        self.assertEqual(model["kind"], "sidebar")
        history, writer = model["children"]
        self.assertEqual(
            [history["id"], writer["id"]], ["activities", "create_activity"]
        )
        self.assertEqual(history["children"][0]["text"], "Workshop")
        self.assertEqual(writer["children"][0]["kind"], "spacer")

    def test_content_only_sidebar_keeps_content_and_has_no_destination(self):
        _, _, _, settings = runtime.select(".")
        settings["layout"] = "sidebar"
        (content,) = runtime._visual_nodes(runtime.Session(), [], settings)
        self.assertEqual(content["kind"], "column")
        self.assertEqual(
            [node["kind"] for node in content["children"]],
            ["heading", "text", "spacer"],
        )

    def test_unplaced_tools_keep_their_inherited_order(self):
        layout = Path("hug.layout.toml")
        layout.write_text(
            layout.read_text(encoding="utf-8").replace(
                '  { kind = "tool", target = "activities.py:activities", id = "tool_42" },',
                "",
            ),
            encoding="utf-8",
        )
        nodes = self.open().root["children"]
        self.assertEqual(
            [node["id"] for node in nodes[-2:]], ["create_activity", "activities"]
        )

    def test_stale_columns_refuse_mapping(self):
        path, names, text, settings = runtime.select(".")
        settings["visual"]["results"][HISTORY]["columns"] = ["title", "removed"]
        with self.assertRaisesRegex(runtime.Unsupported, "result fields changed"):
            module = _worker._load(path)
            _worker._async_worker(
                lambda aw: runtime.prepare(
                    runtime.Session(), module, path, names, aw, text, settings
                )
            )

    def test_manual_reader_keeps_its_explicit_submission(self):
        self.path.write_text(
            ACTIVITIES.replace("return _activities", "return list(_activities)"),
            encoding="utf-8",
        )
        session = self.open()
        reader = session.root["children"][2]
        self.assertEqual(reader["kind"], "form")
        self.assertEqual(reader["presentation"], VIEW)
        self.assertIn("error", session.respond(READ))
        reply = session.respond({"action": "submit", "id": "activities", "values": {}})
        self.assertEqual(reply["records"]["rows"], [])

    def test_named_scope_isolation(self):
        self.assertNotIn("visual", runtime.select("create_activity")[3])


if __name__ == "__main__":
    unittest.main()
