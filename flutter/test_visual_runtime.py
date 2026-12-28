"""Run with the installed core via python -IB flutter/test_visual_runtime.py."""

import json
import sys
import tempfile
import unittest
from contextlib import chdir
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

from hug import _flutter_project, _worker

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

    def test_placement_appearance_follows_exact_key_within_a_page(self):
        local = {"narrow": {"scale": 120}}
        layer = {"scope": "app.py:desk/entry", "rules": local}
        appearance = {"placements": {"desk": {"entry": layer}}}
        for kind in ("table", "form"):
            target = {"kind": kind, "id": "entry"}
            sibling = {"kind": kind, "id": "group.entry"}
            row = {"kind": "row", "children": [sibling, target]}
            root = {"kind": "column", "children": [row]}
            for name in ("other", None):
                runtime._style(root, appearance, name)
                self.assertNotIn("style", target)
            row["children"].reverse()
            runtime._style(root, appearance, "desk")
            self.assertEqual(target.pop("style"), local)
            self.assertNotIn("style", sibling)
            row["children"].append(dict(target))
            with self.assertRaises(runtime.Unsupported):
                runtime._style(root, appearance, "desk")
            self.assertNotIn("style", target)

    def test_keyed_result_rejects_changed_columns_forms_and_row_editors(self):
        columns = ["entry_name", "author"]
        layer = {"rules": {}, "columns": columns, "result": {"wide": {"kind": "table"}}}
        appearance = {"placements": {"home": {"entries": layer}}}
        for node in (
            {"kind": "form", "id": "entries"},
            runtime._TableNode(
                ["author", "entry_name"], {"kind": "table", "id": "entries"}
            ),
            runtime._TableNode(
                ["entry_Name", "author"], {"kind": "table", "id": "entries"}
            ),
            runtime._TableNode(
                columns, {"kind": "table", "id": "entries", "edit": {"id": "fix"}}
            ),
        ):
            with self.assertRaisesRegex(runtime.Unsupported, "read-only table"):
                runtime._style(node, appearance, "home")
            self.assertNotIn("presentation", node)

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

    def test_only_live_text_can_prefill_an_unsent_draft(self):
        from dataclasses import dataclass, field

        @dataclass
        class Row:
            title: str
            _hidden: str
            changed: int
            automatic: str = field(init=False)

        table = {"id": "activities", "kind": "table"}
        control = {
            "name": "activity.title",
            "kind": "str",
            "nullable": False,
            "rows": 4,
        }
        form = {"id": "create_activity", "kind": "form", "fields": [control]}
        link = {
            "target": "activities.py:create_activity",
            "fields": {"activity.title": "title"},
        }
        settings = {
            "scope": "activities.py",
            "visual": {"design": {"prefills": {HISTORY: link}}},
        }

        def check(forms, readers):
            runtime._prefills(forms, readers, settings)

        forms = [table, form]
        readers = {"activities": Row}
        check(forms, readers)
        self.assertEqual(
            table.pop("prefill"),
            {"target": "create_activity", "fields": link["fields"]},
        )
        self.assertNotIn("default", control)
        for subset, available in (([form], readers), ([table], readers), (forms, {})):
            with self.assertRaises(runtime.Unsupported):
                check(subset, available)
        for column in ("_hidden", "changed", "automatic", "missing"):
            link["fields"]["activity.title"] = column
            with self.assertRaises(runtime.Unsupported):
                check(forms, readers)
        link["fields"]["activity.title"] = "title"
        for update in ({"kind": "choice"}, {"nullable": True}, {"reference": True}):
            form["fields"] = [control | update]
            with self.assertRaises(runtime.Unsupported):
                check(forms, readers)
        self.assertNotIn("prefill", table)

    def test_elapsed_preserves_null_and_subsecond_order_across_offsets(self):
        self.assertEqual(runtime._cell(None, True), "—")
        for suffix in ["+00:00", "-04:30"]:
            instant = "2026-10-03 10:20:30.000001" + suffix
            self.assertEqual(runtime._cell(instant, True), instant)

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

    def test_shared_view_keeps_reads_and_explicit_submissions_independent(self):
        self.path.write_text(
            ACTIVITIES
            + """
def archived() -> list[Activity]:
    from pathlib import Path
    Path("invoked").touch()
    return [Activity("Hike", "Kim")]
""",
            encoding="utf-8",
        )
        path, names, text, settings = runtime.select(".")
        visual = settings["visual"]
        other = "activities.py:archived"
        visual["design"]["result_sources"] = {other: HISTORY}
        session = runtime.Session()
        module = _worker._load(path)
        _worker._async_worker(
            lambda aw: runtime.prepare(session, module, path, names, aw, text, settings)
        )
        tools = {
            n["id"]: n
            for n in session.respond({"action": "open"})["root"]["children"]
            if "id" in n
        }
        live = tools["activities"]
        manual = tools["archived"]
        self.assertEqual(live["presentation"], VIEW)
        self.assertEqual(manual["presentation"], VIEW)
        self.assertIsNot(live["presentation"]["wide"], manual["presentation"]["wide"])
        self.assertEqual(live["kind"], "table")
        self.assertEqual(manual["kind"], "form")
        self.assertNotIn("refresh", manual)
        self.assertNotIn(other, visual["design"]["results"])
        self.assertIn("error", session.respond({"action": "read", "id": "archived"}))
        self.assertEqual(session.respond(READ)["rows"], [])
        self.assertFalse(Path("invoked").exists())
        reply = session.respond({"action": "submit", "id": "archived", "values": {}})
        self.assertEqual(reply["records"]["rows"][0][:2], ["Hike", "Kim"])
        self.assertTrue(Path("invoked").exists())
        self.assertEqual(session.respond(READ)["rows"], [])

    def test_shared_views_require_both_active_readers_and_matching_public_shapes(self):
        _, _, _, settings = runtime.select(".")
        visual = settings["visual"]
        other = "activities.py:archived"
        src = visual["results"][HISTORY]
        columns = src["columns"]
        session = runtime.Session()
        session.record_columns["archived"] = columns, set()
        session.record_columns["activities"] = columns, set()
        forms = [
            {"id": "activities", "kind": "form"},
            {"id": "archived", "kind": "form"},
        ]
        links = {other: HISTORY}
        design = visual["design"] | {"result_sources": links, "blocks": []}
        visual["design"] = design
        shapes = visual["results"] = {HISTORY: src, other: src | {"after": ["record"]}}
        self.assertEqual(
            runtime._visual_nodes(session, forms, settings)[1]["presentation"], VIEW
        )
        for subset in ([], forms[:1], forms[1:]):
            with self.assertRaises(runtime.Unsupported):
                runtime._visual_nodes(session, subset, settings)
        for change in (
            {"results": {}},
            {"results": {HISTORY: {}}},
            {"results": {HISTORY: VIEW, other: VIEW}},
            {"result_sources": {other: other}},
            {"result_sources": {other: HISTORY, HISTORY: other}},
            {"result_sources": {other: HISTORY, HISTORY: "activities.py:more"}},
            {"prefills": {other: {}}},
            {"prefills": {HISTORY: {}}},
            {"prefills": {"activities.py:third": {"target": other}}},
        ):
            visual["design"] = design | change
            with self.subTest(change=change), self.assertRaises(runtime.Unsupported):
                runtime._visual_nodes(session, forms, settings)
        visual["design"] = design
        for stale in (
            {},
            src | {"columns": columns[::-1]},
            src | {"fields": [f | {"kind": "int"} for f in src["fields"]]},
        ):
            shapes[other] = stale
            with self.assertRaises(runtime.Unsupported):
                runtime._visual_nodes(session, forms, settings)
        shapes[other] = src
        session.record_columns["archived"] = columns[::-1], set()
        with self.assertRaisesRegex(runtime.Unsupported, "result fields changed"):
            runtime._visual_nodes(session, forms, settings)

    def test_named_scope_isolation(self):
        self.assertNotIn("visual", runtime.select("create_activity")[3])

    def test_curated_subset_preserves_independent_public_access(self):
        self.curate('"activities.py:create_activity"')
        path, names, _, _ = runtime.select(".")
        self.assertEqual(path, self.path.resolve())
        self.assertEqual(names, ["create_activity"])
        self.assertEqual(
            runtime.select("activities.py:export_activity")[1], ["export_activity"]
        )
        self.assertEqual(runtime.select("activities.py:activities")[1], ["activities"])
        self.assertIn("error", self.open().respond(READ))

    @staticmethod
    def curate(members):
        layout = Path("hug.layout.toml")
        text = layout.read_text(encoding="utf-8")
        layout.write_text(
            text.replace("version = 1", f"version = 1\nmembers = [{members}]"),
            encoding="utf-8",
        )

    def test_curated_empty_receipt_and_direct_launch_do_not_import(self):
        self.curate("")
        self.path.write_text(
            "raise RuntimeError('never import')\n" + ACTIVITIES, encoding="utf-8"
        )
        receipt = _flutter_project.catalog("activities")["module_review"]
        for args in (
            ["."],
            ["activities.py"],
            ["--project-review", receipt, "activities.py"],
        ):
            with (
                self.subTest(args=args),
                patch.object(sys, "argv", ["runtime.py", *args]),
                patch.object(runtime, "desktop", lambda session: session),
            ):
                session = runtime.main()
                self.assertEqual(
                    [child["kind"] for child in session.root["children"]],
                    ["heading", "text", "spacer"],
                )
                self.assertEqual(session.forms, {})
                self.assertEqual(session.tables, {})
                self.assertIn("error", session.respond(READ))
        self.path.write_text(ACTIVITIES, encoding="utf-8")
        with self.assertRaisesRegex(runtime.Unsupported, "changed"):
            runtime.select("activities.py", reviewed=receipt)

    def test_empty_project_selection_does_not_import_siblings_or_packages(self):
        package = Path("art")
        package.mkdir()
        (package / "__init__.py").write_text(
            "raise RuntimeError('never import')\n", encoding="utf-8"
        )
        (package / "activities.py").write_text(
            "raise RuntimeError('never import')\n" + ACTIVITIES, encoding="utf-8"
        )
        self.curate("")
        settings = Path("hug.layout.toml")
        settings.write_text(
            settings.read_text(encoding="utf-8").replace(
                "activities.py", "art/activities.py"
            ),
            encoding="utf-8",
        )
        with (
            patch.object(sys, "argv", ["runtime.py", "--web", "."]),
            patch.object(runtime, "web", lambda project, no_open: project),
        ):
            project = runtime.main()
        chosen = project.respond({"action": "browse", "module": "art.activities"})[
            "project"
        ]
        self.assertEqual(chosen["sections"], [])
        self.assertTrue(chosen["content_only"])
        self.assertEqual(chosen["initializers"], [])
        launch = project.respond(
            {"action": "activate", "review": chosen["review"], "trusted": True}
        )
        self.assertEqual(launch["root"]["children"][0]["text"], "Workshop")
        self.assertIn("error", project.respond(READ))


if __name__ == "__main__":
    unittest.main()
