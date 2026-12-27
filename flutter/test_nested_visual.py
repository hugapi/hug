from test_visual_runtime import runtime
import unittest


class Projection(unittest.TestCase):
    def test_only_reviewed_tools(self):
        forms = [dict(kind="form", id=name, title=name) for name in ("write", "other")]
        placements = [
            dict(kind="tool", id=str(i), target=f"a.py:{name}")
            for i, name in enumerate(("write", "excluded", "write"))
        ]
        block = dict(kind="tabs", id="items", label="Log", children=placements)
        model = dict(scope="a.py", layout="sidebar", visual={"design": {"blocks": [block]}})
        pages = runtime._visual_nodes(None, forms, model)
        self.assertEqual([page["id"] for page in pages], ["write", "other"])
        self.assertEqual(pages[0]["title"], "Log")
        group = pages[0]["children"][0]
        self.assertTrue(group["visual_block"])
        self.assertEqual([item["control"] for item in group["children"]], forms[:1])
        self.assertNotIn("excluded", str(pages))

    def test_unknown_child_fails_closed(self):
        model = dict(scope="a.py", layout="grid", visual={"design": {
            "blocks": [{"kind": "card", "children": [{"kind": "fetch"}]}]
        }})
        with self.assertRaises(runtime.Unsupported):
            runtime._visual_nodes(None, [], model)


if __name__ == "__main__":
    unittest.main()
