"""Design a typed function in a fresh directory. Use a known local implementation only."""

import ast
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

SIGNATURE = {
    "path": "actions.py",
    "name": "calculate_shipping",
    "fields": [
        {
            "name": "weight",
            "kind": "float",
            "nullable": False,
            "initial": {"kind": "required"},
        },
        {
            "name": "international",
            "kind": "bool",
            "nullable": False,
            "initial": {"kind": "value", "value": "false"},
        },
    ],
    "result": "float",
}
SOURCE = """def calculate_shipping(
    *,
    weight: float,
    international: bool = False,
) -> float:
    raise NotImplementedError
"""
WORKER = Path(RUNTIME).with_name("hug" + SUFFIX)


class NewFunction(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="New function "))
        )
        self.path = self.root / "actions.py"
        self.editor = self.enterContext(
            server(self.root, HUG, "design", "--no-open", python=sys.executable)
        )
        self.assertEqual(api(self.editor, "project")["targets"], [])

    def propose(self, mode="review", signature=SIGNATURE, **kwargs):
        return api(self.editor, "stub", mode=mode, signature=signature, **kwargs)

    def create(self):
        inspection = self.propose("preview")
        self.assertIn('type="text" inputmode="decimal"', inspection["html"])
        self.assertIn('type="checkbox"', inspection["html"])
        self.assertNotIn("<form", inspection["html"])
        self.assertNotIn("digest", inspection)
        self.assertEqual(inspection["source"], SOURCE)
        review = self.propose()
        self.assertEqual(review["body_line"], 6)
        self.assertIn("raise NotImplementedError", review["diff"])
        self.assertEqual(list(self.root.iterdir()), [])
        saved = self.propose("save", digest=review["digest"], acknowledged=True)
        self.assertEqual(self.path.read_bytes(), SOURCE.encode())
        return saved

    def test_run_review_explains_the_placeholder_on_a_new_function_and_page(self):
        page = {"path": "desk.py", "name": "home", "heading": "Shipping", "route": "/"}
        plan = self.propose(page=page)
        saved = self.propose(
            "save", page=page, digest=plan["digest"], acknowledged=True
        )

        def review(target, surface):
            doc = api(self.editor, "open", target=target)
            return api(
                self.editor,
                "runreview",
                target=target,
                revision=doc["revision"],
                surface=surface,
            )

        for target in [saved["target"], saved["function_target"]]:
            for surface in ["native", "web"]:
                self.assertIn(
                    "NotImplementedError on line 6",
                    review(target, surface)["unfinished"],
                )
        self.path.write_text(
            SOURCE.replace("raise NotImplementedError", "return weight * 1.25")
        )
        for target in [saved["target"], saved["function_target"]]:
            self.assertNotIn("unfinished", review(target, "native"))

    def test_reopened_run_warns_only_for_the_selected_placeholder(self):
        page = {"path": "desk.py", "name": "home", "heading": "Shipping", "route": "/"}
        plan = self.propose(page=page)
        self.propose("save", page=page, digest=plan["digest"], acknowledged=True)
        self.path.write_text(
            SOURCE
            + '\ndef available(weight: float):\n    return "raise NotImplementedError"\n'
            + '\nraise AssertionError("must not import on reopen")\n'
        )
        with server(
            self.root, HUG, "design", "--no-open", python=sys.executable
        ) as other:
            targets = {
                item["name"]: index
                for index, item in enumerate(api(other, "project")["targets"])
            }

            def review(name, surface):
                target = targets[name]
                doc = api(other, "open", target=target)
                # Static evidence doesn't restore another editor's undo or handoff.
                self.assertNotIn("body_line", doc)
                return api(
                    other,
                    "runreview",
                    target=target,
                    revision=doc["revision"],
                    surface=surface,
                )

            for surface in ("native", "web"):
                self.assertNotIn("unfinished", review("available", surface))
                for name in ("calculate_shipping", "home"):
                    notice = review(name, surface).get("unfinished", "")
                    self.assertIn("NotImplementedError on line 6", notice)
                    self.assertIn("actions.py", notice)
            self.path.write_text(
                SOURCE.replace("raise NotImplementedError", "return weight")
            )
            for name in ("calculate_shipping", "home"):
                self.assertNotIn("unfinished", review(name, "native"))

    def test_implement_in_code_then_reopen_and_run_with_hug_alone(self):
        saved = self.create()
        page = api(self.editor, "open", target=saved["target"])
        position = api(
            self.editor, "location", target=saved["target"], revision=page["revision"]
        )
        self.assertEqual((position["file"], position["line"]), ("actions.py", 6))
        self.assertEqual(page["body_line"], 6)
        implementation = SOURCE.replace(
            "raise NotImplementedError",
            "return weight * (4.5 if international else 1.25)",
        )
        self.path.write_bytes(implementation.encode())
        refreshed = api(self.editor, "open", target=saved["target"])
        self.assertNotEqual(page["revision"], refreshed["revision"])
        self.assertNotIn("body_line", refreshed)
        api(
            self.editor,
            "location",
            target=saved["target"],
            revision=page["revision"],
            status=409,
        )
        current = api(
            self.editor,
            "location",
            target=saved["target"],
            revision=refreshed["revision"],
        )
        self.assertEqual(current["line"], 1)
        api(self.editor, "reverse", token=saved["reverse"], status=409)
        self.assertEqual(self.path.read_bytes(), implementation.encode())
        with server(
            self.root,
            WORKER,
            "ui",
            "--no-open",
            "actions.py:calculate_shipping",
            python=RUNTIME,
        ) as app:
            markup, cookie = request(app)
            self.assertIn("Calculate Shipping", markup)
            response, _ = request(
                app,
                body=urlencode(
                    {
                        "weight": "10",
                        "_hug_csrf": re.search(
                            r'name="_hug_csrf" value="([^"]+)"', markup
                        )[1],
                    }
                ),
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Cookie": cookie.split(";")[0],
                    "Origin": f"http://{app.netloc}",
                },
            )
            self.assertIn('<pre id="hug-result">12.5</pre>', response)

    def test_preview_a_saved_example_on_an_unsaved_stub(self):
        source = self.root / "baseline.py"
        source.write_text(
            "import hug\nfrom pathlib import Path\nPath('imported').touch()\n"
            "@hug.example(weight=10, international=True).named('International').returns(45)\n"
            "@hug.example(weight=-1).named('Negative').raises(ValueError)\n"
            "def quote(weight: float, international: bool=False): raise AssertionError\n"
        )
        api(self.editor, "rescan")
        opened = api(self.editor, "open", target=0)
        preview = self.propose("preview")
        self.assertEqual(preview["source"], SOURCE)

        def load(index=0, fields=None, status=200):
            return api(
                self.editor,
                "stubexample",
                target=0,
                revision=opened["revision"],
                id=opened["examples"][index]["id"],
                signature=SIGNATURE
                if fields is None
                else SIGNATURE | {"fields": fields},
                status=status,
            )

        self.assertEqual(
            load(),
            {
                "inputs": {"weight": 10, "international": True},
                "expectation": {"kind": "returns", "value": 45},
            },
        )
        self.assertEqual(
            load(1),
            {
                "inputs": {"weight": -1},
                "expectation": {"kind": "raises", "value": "ValueError"},
            },
        )
        weight, international = SIGNATURE["fields"]
        for fields in (
            [weight],
            [weight | {"kind": "str"}, international],
            [weight, international, weight | {"name": "height"}],
        ):
            load(fields=fields, status=409)
        self.assertEqual(self.propose("preview"), preview)
        source.write_text(source.read_text().replace("weight=10", "weight=11"))
        load(status=409)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_save_example_before_implementation_and_catch_price_drift(self):
        saved = self.create()
        target = saved["target"]
        companion = self.path.with_suffix(".calculate_shipping.examples.json")
        inputs = {"weight": 10, "international": True}
        expected = {"kind": "returns", "value": 45}

        def ask(op, **args):
            return api(self.editor, op, target=target, **args)

        def load(doc, expectation):
            (case,) = doc["examples"]
            self.assertEqual(case["source"], "companion")
            self.assertEqual(case["case_id"], "international")
            selection = {"revision": doc["revision"], "id": case["id"]}
            self.assertEqual(
                ask("examplepreview", **selection),
                {"inputs": inputs, "expectation": expectation},
            )
            return selection

        doc = ask("open")
        self.assertTrue(doc["example_editable"])
        edit = {"kind": "create", "id": "international"}
        for expectation in ({"kind": "input"}, expected):
            case = {
                "name": "International",
                "inputs": inputs,
                "expectation": expectation,
            }
            change = {
                "revision": doc["revision"],
                "example_revision": doc.get("example_revision"),
                "edit": edit | {"case": case},
            }
            before = companion.read_bytes() if companion.exists() else None
            review = ask("examplechange", **change)
            self.assertEqual(review["file"], companion.name)
            self.assertIn(
                "International" if before is None else '"value": 45', review["diff"]
            )
            self.assertEqual(
                companion.read_bytes() if companion.exists() else None, before
            )
            ask("examplechange", **change, digest=review["digest"], acknowledged=True)
            self.assertEqual(
                json.loads(companion.read_bytes()),
                {"version": 1, "cases": [{"id": "international", **case}]},
            )
            self.assertEqual(self.path.read_bytes(), SOURCE.encode())
            doc = ask("open")
            stub = load(doc, expectation)
            if expectation["kind"] == "input":
                ask("exampletest", **stub, status=409)
                edit = {"kind": "replace", "selection": stub["id"]}
        self.assertEqual(doc["body_line"], saved["body_line"])
        self.assertIn(
            "NotImplementedError on line 6", ask("exampletest", **stub)["review"]
        )
        ask("exampletest", **stub, trust=True, status=409)
        api(self.editor, "reverse", token=saved["reverse"], status=409)
        self.assertCountEqual(self.root.iterdir(), [self.path, companion])
        original = companion.read_bytes()

        # Simulate the preferred editor saving the implementation at the
        # handoff location. Only the explicit, trusted assertion may import it.
        location = ask("location", revision=doc["revision"])
        self.assertEqual((location["file"], location["line"]), ("actions.py", 6))
        events = self.root / "events"
        log = f"with Path({str(events)!a}).open('a') as log: "
        implementation = (
            "from pathlib import Path\n"
            + log
            + 'print("import", file=log)\n'
            + SOURCE.replace(
                "raise NotImplementedError",
                log
                + 'print("call", file=log)\n    return weight * (4.5 if international else 1.25)',
            )
        )
        previous = stub
        trace = []
        for rate, passed in (("4.5", True), ("4.75", False)):
            source = implementation.replace("4.5 if", rate + " if").encode()
            self.path.write_bytes(source)
            ask("examplepreview", **previous, status=409)
            ask("exampletest", **previous, status=409)
            doc = ask("open")
            self.assertNotIn("body_line", doc)
            selected = load(doc, expected)
            self.assertNotEqual(selected["id"], previous["id"])
            plan = ask("exampletest", **selected)
            self.assertEqual(plan["expectation"], expected)
            self.assertEqual(
                events.read_text().splitlines() if events.exists() else [], trace
            )
            once = selected | {"approval": plan["approval"], "trust": True}
            # Request disclosure only for the deliberately changed price.
            result = ask("exampletest", **once, show_result=not passed)
            self.assertEqual(result["passed"], passed)
            if passed:
                self.assertNotIn("observed", result)
            else:
                self.assertEqual(result["observed"], {"kind": "returns", "value": 47.5})
            ask("exampletest", **once, status=409)
            trace.extend(["import", "call"])
            self.assertEqual(events.read_text().splitlines(), trace)
            self.assertEqual(self.path.read_bytes(), source)
            self.assertEqual(companion.read_bytes(), original)
            previous = selected

    def test_reversible_only_before_implementation(self):
        saved = self.create()
        for redo in (True, False):
            plan = api(self.editor, "reverse", token=saved["reverse"])
            self.assertIn("raise NotImplementedError", plan["diff"])
            result = api(
                self.editor,
                "reverse",
                token=saved["reverse"],
                digest=plan["digest"],
                acknowledged=True,
            )
            self.assertEqual(result["redo"], redo)
            self.assertEqual(self.path.exists(), not redo)
            api(self.editor, "reverse", token=saved["reverse"], status=409)
            saved = result
        self.assertEqual(self.path.read_bytes(), SOURCE.encode())

    def test_reject_collision_stale_review_and_invalid_input(self):
        digest = self.propose()["digest"]
        self.propose("save", digest=digest, status=409)
        self.propose(
            "save",
            signature=dict(SIGNATURE, result="int"),
            digest=digest,
            acknowledged=True,
            status=409,
        )
        for path in ("../x.py", "hug.py", "nested/a.py", "data.txt", "__init__.py"):
            self.propose(signature=dict(SIGNATURE, path=path), status=409)
        self.propose(signature=dict(SIGNATURE, name="_private"), status=409)
        self.assertEqual(list(self.root.iterdir()), [])
        self.path.with_suffix(".hug.toml").write_text("[calculate_shipping]\n")
        self.propose("save", digest=digest, acknowledged=True, status=409)
        self.assertFalse(self.path.exists())
        self.path.write_text("# Keep me\n")
        self.propose("save", digest=digest, acknowledged=True, status=409)
        self.assertEqual(self.path.read_text(), "# Keep me\n")

    def test_literal_choices_keep_declared_order_and_refuse_local_shadow(self):
        fields = [
            {
                "name": "size",
                "kind": "str",
                "nullable": False,
                "initial": {"kind": "value", "value": "small"},
                "choices": ["small", "large"],
            }
        ]
        signature = dict(SIGNATURE, fields=fields)
        review = self.propose(signature=signature)
        self.assertIn('Literal["small", "large"]', review["source"])
        self.assertIn("<select", review["html"])
        self.assertLess(review["html"].index("small"), review["html"].index("large"))
        self.propose(
            signature=dict(
                signature, fields=[dict(fields[0], choices=["small", "small"])]
            ),
            status=409,
        )
        (self.root / "typing.py").write_text(
            "raise AssertionError('unexpected import')\n"
        )
        self.propose(
            "save",
            signature=signature,
            acknowledged=True,
            digest=review["digest"],
            status=409,
        )
        self.assertFalse(self.path.exists())

    def test_literal_defaults_keep_their_meanings(self):
        text = 'Hello "there"\n# literal text'
        fields = [
            {
                "name": "message",
                "kind": "str",
                "nullable": False,
                "initial": {"kind": "value", "value": text},
            },
            {
                "name": "count",
                "kind": "int",
                "nullable": False,
                "initial": {"kind": "value", "value": "9007199254740993"},
            },
            {
                "name": "items",
                "kind": "list[str]",
                "nullable": True,
                "initial": {"kind": "none"},
            },
        ]
        draft = self.propose(signature=dict(SIGNATURE, fields=fields, result=None))
        module = ast.parse(draft["source"])
        self.assertEqual(len(module.body), 1)
        function = module.body[0]
        self.assertIsNone(function.returns)
        self.assertEqual(
            [ast.literal_eval(item) for item in function.args.kw_defaults],
            [text, 9007199254740993, None],
        )
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
