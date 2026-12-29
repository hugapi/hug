import inspect
import unittest

from test_visual_runtime import runtime


class Projection(unittest.TestCase):
    def test_only_reviewed_tools(self):
        forms = [
            {"kind": "form", "id": name, "title": name} for name in ("write", "other")
        ]
        placements = [
            {"kind": "tool", "id": str(i), "target": f"a.py:{name}"}
            for i, name in enumerate(("write", "excluded", "write"))
        ]
        block = {"kind": "tabs", "id": "items", "label": "Log", "children": placements}
        model = {
            "scope": "a.py",
            "layout": "sidebar",
            "visual": {"design": {"blocks": [block]}},
        }
        pages = runtime._visual_nodes(None, forms, model)
        self.assertEqual([page["id"] for page in pages], ["write", "other"])
        self.assertEqual(pages[0]["title"], "Log")
        group = pages[0]["children"][0]
        self.assertTrue(group["visual_block"])
        self.assertEqual([item["control"] for item in group["children"]], forms[:1])
        self.assertNotIn("excluded", str(pages))

    def test_reuse_has_independent_ids_and_never_reaches_an_action(self):
        usage = {"kind": "reuse", "id": "footer", "target": "info", "padding": 20}
        child = {"kind": "text", "id": "prompt", "text": "Log a task"}
        definition = {"kind": "card", "id": "info", "padding": 10, "children": [child]}
        model = {
            "scope": "a.py",
            "layout": "grid",
            "visual": {"design": {"blocks": [usage, definition]}},
        }
        copy, original = runtime._visual_nodes(None, [], model)
        self.assertEqual(
            (copy["kind"], copy["id"], copy["padding"]), ("card", "footer", 20)
        )
        self.assertEqual(copy["children"][0]["id"], "footer/prompt")
        self.assertEqual(original["children"][0]["id"], "prompt")
        self.assertEqual(original["padding"], 10)
        for kind in ["tool", "reuse"]:
            definition["children"] = [{"kind": kind, "id": "bad", "target": "info"}]
            with self.assertRaises(runtime.Unsupported):
                runtime._visual_nodes(None, [], model)
        usage["target"] = "missing"
        with self.assertRaises(runtime.Unsupported):
            runtime._visual_nodes(None, [], model)

    def test_reuse_overrides_only_matching_style_properties(self):
        style = {
            "shared": {"accent": "#123456", "scale": 125, "spacing": 20},
            "narrow": {"spacing": 8, "accent": "#654321"},
        }
        original = {"kind": "card", "id": "info", "style": style}
        link = {"kind": "reuse", "id": "copy", "target": "info"}
        local = {"shared": {"accent": "#abcdef"}, "wide": {"spacing": 32}}
        model = {
            "scope": "a.py",
            "layout": "grid",
            "visual": {"design": {"blocks": [original, link]}},
        }
        link["style"] = local
        definition, copy = runtime._visual_nodes(None, [], model)
        self.assertEqual(
            copy["style"],
            {
                "shared": {"accent": "#abcdef", "scale": 125, "spacing": 20},
                "narrow": {"spacing": 8, "accent": "#654321"},
                "wide": {"spacing": 32},
            },
        )
        self.assertEqual(definition["style"]["shared"]["accent"], "#123456")
        self.assertNotIn("wide", style)
        self.assertEqual(local["shared"], {"accent": "#abcdef"})

        # Inherited edits propagate without replacing the local accent.
        style["shared"]["scale"] = 150
        self.assertEqual(
            runtime._visual_nodes(None, [], model)[1]["style"]["shared"],
            {"accent": "#abcdef", "scale": 150, "spacing": 20},
        )
        del local["shared"]
        self.assertEqual(
            runtime._visual_nodes(None, [], model)[1]["style"], style | local
        )
        del link["style"]
        self.assertEqual(runtime._visual_nodes(None, [], model)[1]["style"], style)

    def test_snapshot_reuses_one_approved_table_in_either_placement_order(self):
        target = "a.py:recent"
        reader = {
            "kind": "table",
            "id": "recent",
            "title": "Recent",
            "automatic": True,
            "refresh": "write",
            "columns": ["Name"],
        }
        table = {"kind": "tool", "id": "reader", "target": target}
        copy = {"kind": "snapshot", "id": "copy", "target": target, "view": "cards"}
        design = {"blocks": [table, copy]}
        model = {
            "scope": "a.py",
            "layout": "grid",
            "visual": {
                "design": design,
                "results": {target: {"columns": ["name"]}},
            },
        }
        session = runtime.Session()

        def no_read():
            self.fail("Placing a snapshot must not invoke the reader.")

        session.tables["recent"] = (no_read, ["name"], 20, None, {})
        for index in (0, 1):
            nodes = runtime._visual_nodes(session, [reader.copy()], model)
            self.assertTrue(nodes[index]["snapshot_source"])
            snapshot = nodes[1 - index]
            self.assertEqual(snapshot["source"], "recent")
            self.assertFalse(
                {"control", "rows", "refresh", "columns"} & snapshot.keys()
            )
            self.assertEqual(list(session.tables), ["recent"])
            design["blocks"].reverse()
        for forms in (
            [],
            [dict(reader, automatic=False)],
            [dict(reader, prefill={"target": "write"})],
            [dict(reader, kind="form")],
            [dict(reader, refresh="")],
        ):
            with self.assertRaises(runtime.Unsupported):
                runtime._visual_nodes(session, forms, model)
        for kind in ("selection", "chart", "custom", "summary"):
            design["results"] = {target: {"targets": {"wide+web": {"kind": kind}}}}
            with self.assertRaises(runtime.Unsupported):
                runtime._visual_nodes(session, [reader.copy()], model)
        del design["results"]
        session.tables["recent"] = (no_read, ["renamed"], 20, None, {})
        with self.assertRaises(runtime.Unsupported):
            runtime._visual_nodes(session, [reader.copy()], model)

    def test_unknown_child_fails_closed(self):
        model = {
            "scope": "a.py",
            "layout": "grid",
            "visual": {
                "design": {
                    "blocks": [{"kind": "card", "children": [{"kind": "fetch"}]}]
                }
            },
        }
        with self.assertRaises(runtime.Unsupported):
            runtime._visual_nodes(None, [], model)

    def test_breakpoint_visibility_requires_live_independence(self):
        def quote(weight: int):
            raise AssertionError("A placement must never execute a form.")

        block = {
            "kind": "tool",
            "target": "a.py:quote",
            "id": "q",
            "variants": {"narrow": {"visible": False}},
        }
        field = {"name": "weight", "kind": "int"}
        form = {"kind": "form", "id": "quote", "fields": [field]}
        session = runtime.Session()
        session.forms["quote"] = object()
        functions = [(quote, inspect.signature(quote))]

        def place(*others, layout="grid", blocks=None, **settings):
            model = {
                "scope": "a.py",
                "layout": layout,
                "visual": {"design": {"blocks": blocks or [block], **settings}},
            }
            return runtime._visual_nodes(session, [form, *others], model, functions)[0]

        self.assertTrue(place()["manual_visibility"])
        for extra in ({"refresh": "save quote"}, {"prefill": {"target": "quote"}}):
            with self.assertRaises(runtime.Unsupported):
                place({"id": "read", "kind": "table", **extra})
        with self.assertRaises(runtime.Unsupported):
            place(layout="sidebar")
        with self.assertRaises(runtime.Unsupported):
            place(forms={"a.py:quote": {"confirmation": "Continue?"}})
        with self.assertRaises(runtime.Unsupported):
            place(
                blocks=[
                    {
                        "kind": "tabs",
                        "id": "t",
                        "children": [{"kind": "card", "id": "c", "children": [block]}],
                    }
                ]
            )
        for change in (
            {"name": "_actor"},
            {"kind": "records"},
            {"reference": True},
            {"available_if": {}},
            {"requirement": {}},
        ):
            form["fields"] = [field | change]
            with self.assertRaises(runtime.Unsupported):
                place()
        form["fields"] = [field]
        session.channels["quote"] = "peer"
        with self.assertRaises(runtime.Unsupported):
            place()


if __name__ == "__main__":
    unittest.main()
