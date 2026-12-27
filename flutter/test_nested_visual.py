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


if __name__ == "__main__":
    unittest.main()
