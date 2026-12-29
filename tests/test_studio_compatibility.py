"""Installed Flutter Studio and Core, from a disposable working directory."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path

CHECK = Path(__file__).resolve().parents[1] / "designer/tools/check_form.py"


@unittest.skipUnless(find_spec("hug_studio"), "requires the Flutter Studio wheel")
class StudioCompatibility(unittest.TestCase):
    def setUp(self):
        if not find_spec("hug_studio.launch"):
            self.skipTest("requires the Flutter Studio launcher")
        self.tools = runpy.run_path(str(CHECK))
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory)

    def cli(self, *args):
        return subprocess.check_output(
            [self.tools["CLI"], *args],
            env={**os.environ, "HUG_PYTHON": sys.executable},
            timeout=20,
            text=True,
        )

    @contextmanager
    def open_form(self, target):
        args = self.tools["session_args"](target)
        with self.tools["Session"](self.tools["EDITOR"], args, native=True) as session:
            call = self.tools["Forms"](session).request
            yield call, call("project"), call("open", target=0)

    def test_preview_defaults_are_typed_and_leave_expressions_out(self):
        Path("cost.py").write_text(
            'def cost(strict: bool = False, count: int = 9007199254740993, label: str = "draft"):\n'
            "    return count\n"
        )
        target = "cost.py:cost"
        core = self.tools["check"](target)
        with self.open_form(target) as (_, project, opened):
            flag, count, label = opened["fields"]
            self.assertIs(flag["preview_default"], False)
            self.assertEqual(count["preview_default"], "9007199254740993")
            self.assertNotIn("preview_default", label)
            for field in opened["fields"]:
                self.assertNotIn("default", field)
            for field, wrong in (
                (flag, 0),
                (count, "9007199254740992"),
                (label, "draft"),
            ):
                with self.subTest(field=field["name"]):
                    changed = [
                        f | {"preview_default": wrong} if f is field else f
                        for f in opened["fields"]
                    ]
                    with self.assertRaisesRegex(ValueError, "Input descriptions"):
                        self.tools["compare"](
                            core, project, opened | {"fields": changed}
                        )

    def test_inert_projection_and_disagreement(self):
        source = Path("shop.py")
        source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "from typing import Annotated, Literal\nimport hug\n"
            "def offer(price: Annotated[int, hug.Range(ge=1)], *, "
            'plan: Literal["A", "B"]="A", _owner: str="private-canary"):\n'
            '    Path("called").touch()\n'
        )
        target = "shop.py:offer"
        core = self.tools["check"](target)
        with self.open_form(target) as (call, project, opened):
            self.assertNotIn("private-canary", json.dumps([core, project, opened]))
            self.assertEqual(project["targets"][0]["fields"], ["price", "plan"])
            self.assertEqual(core["fields"][1]["binding"], "keyword_only")
            self.assertEqual(core["fields"][1]["choices"], ["A", "B"])
            with self.assertRaisesRegex(ValueError, "disagree on button"):
                self.tools["compare"](
                    core, project, opened | {"overrides": {"button": "Other"}}
                )
            opened["fields"][0]["bounds"]["limits"]["ge"] = 0
            with self.assertRaisesRegex(ValueError, "Input descriptions"):
                self.tools["compare"](core, project, opened)
            draft = {
                "target": 0,
                "revision": opened["revision"],
                "overrides": {"button": "Quote"},
            }
            call("preview", **draft)
            plan = call("review", **draft)
            source.write_text(source.read_text() + "# another editor\n")
            with self.assertRaises(self.tools["StudioError"]):
                call("save", digest=plan["digest"], **draft)
        self.assertFalse(source.with_suffix(".hug.toml").exists())
        self.assertFalse(Path("imported").exists())
        self.assertFalse(Path("called").exists())

    def test_adjacent_form_previews_and_refuses_a_changed_contract(self):
        source = Path("shop.py")
        source.write_text(
            'from pathlib import Path\nPath("imported").touch()\nimport hug\n'
            "@hug.example(weight=10, international=False).returns(12.5)\n"
            "def quote(weight, international=True):\n"
            '    Path("called").touch()\n'
            "    return weight * (4.50 if international else 1.25)\n"
        )
        stub = source.with_suffix(".pyi")
        stub.write_text(
            "from builtins import float as Mass\n"
            "def quote(weight: Mass, international: bool | None = ...) -> Mass: ...\n"
        )
        target = "shop.py:quote"
        core = self.tools["check"](target)
        self.assertEqual(
            [f["control"] for f in core["fields"]], ["number", "nullable_checkbox"]
        )
        self.assertEqual(len(core["examples"]["cases"]), 1)
        with self.open_form(target) as (call, _, opened):
            draft = {
                "target": 0,
                "revision": opened["revision"],
                "overrides": {"button": "Quote"},
            }
            plan = call("review", **draft)
            stub.write_text(stub.read_text().replace("float", "int"))
            with self.assertRaises(self.tools["StudioError"]):
                call(
                    "examplepreview",
                    target=0,
                    revision=opened["revision"],
                    id=opened["examples"][0]["id"],
                )
            with self.assertRaises(self.tools["StudioError"]):
                call("save", digest=plan["digest"], **draft)
        self.assertEqual(self.tools["check"](target)["fields"][0]["type"], "int")
        self.assertFalse(source.with_suffix(".hug.toml").exists())
        self.assertFalse(Path("imported").exists())
        self.assertFalse(Path("called").exists())

    @unittest.skipUnless(find_spec("PIL"), "requires the Pillow fixture")
    def test_owned_image_refuses_stale_save_and_reopens_hand_edit(self):
        runpy.run_path(str(Path(__file__).with_name("owned_image.py")))["generate"]()
        target = "app.py:resize_sample"
        source = Path("app.py")
        settings = Path("app.hug.toml")
        self.assertEqual(
            json.loads(self.cli("run", target, "--width", "37")),
            ["RGB", [37, 120], [65, 105, 225]],
        )
        with self.open_form(target) as (call, _, opened):
            draft = {
                "target": 0,
                "revision": opened["revision"],
                "overrides": {"button": "Resize"},
            }
            review = call("review", **draft)
            edited = (
                source.read_text()
                .replace("width: int = 160)", "width: int = 160, height: int = 96)")
                .replace("[width, 120]", "[width, height]")
            )
            source.write_text(edited)
            with self.assertRaises(self.tools["StudioError"]):
                call("save", digest=review["digest"], **draft)
            self.assertFalse(settings.exists())
        with self.open_form(target) as (call, project, opened):
            self.assertEqual(project["targets"][0]["fields"], ["width", "height"])
            draft = {
                "target": 0,
                "revision": opened["revision"],
                "overrides": {"fields": {"height": {"label": "Print height"}}},
            }
            review = call("review", **draft)
            self.assertIn("Print height", review["diff"])
            call("save", digest=review["digest"], **draft)
        self.assertEqual(source.read_text(), edited)
        self.assertIn("Print height", settings.read_text())
        self.assertEqual(
            json.loads(self.cli("run", target, "--width", "37", "--height", "53")),
            ["RGB", [37, 53], [65, 105, 225]],
        )

    def test_shared_workshop_titles_and_examples(self):
        examples = CHECK.parents[2] / "examples"
        for folder, name, function, title in (
            ("image_workshop", "workshop", "compare", "Image workshop"),
            ("data_explorer", "explorer", "report", "Ceramics market"),
        ):
            with self.subTest(folder=folder):
                for source in (examples / folder).glob(f"{name}.*"):
                    Path(source.name).write_bytes(source.read_bytes())
                core = self.tools["check"](f"{name}.py:{function}")
                self.assertEqual(core["presentation"]["title"]["value"], title)
                self.assertEqual(len(core["examples"]["cases"]), 2)
                self.assertFalse(Path("selection.csv").exists())
                self.assertFalse(Path("landscape.png").exists())

    @unittest.skipUnless(find_spec("idna"), "requires the idna fixture")
    def test_installed_declaration_to_reviewed_wrapper(self):
        evidence = json.loads(self.cli("inspect", "idna.encode", "--json"))
        self.assertTrue(evidence["external"])
        self.assertEqual(evidence["returns"], "bytes")
        preview = self.cli("adapt", "idna.encode", "--preview")
        self.assertIn(ascii(evidence["signature"]), preview)
        self.cli("adapt", "idna.encode")
        source = Path("idna_encode.py")
        self.assertEqual(source.read_text(), preview)
        target = "idna_encode.py:encode"
        core = self.tools["check"](target)
        self.assertEqual(core["return_type"], "str")
        names = [p["name"] for p in evidence["parameters"]]
        self.assertEqual([f["name"] for f in core["fields"]], names)
        edits = {
            "fields": {"s": {"label": "Domain", "hint": "Include the suffix"}},
            "button": "Convert",
            "result_label": "ASCII domain",
            "wrap_result": False,
            "order": names[::-1],
        }
        with self.open_form(target) as (call, _, opened):
            draft = {"target": 0, "revision": opened["revision"], "overrides": edits}
            plan = call("review", **draft)
            self.assertIn("Domain", plan["diff"])
            call("preview", **draft)
            call("save", digest=plan["digest"], **draft)
        self.assertEqual(source.read_text(), preview)
        reopened = self.tools["check"](target)
        presentation = reopened["presentation"]
        self.assertEqual(presentation["fields"]["s"]["label"]["value"], "Domain")
        self.assertEqual(
            presentation["fields"]["s"]["hint"]["value"], "Include the suffix"
        )
        self.assertEqual(presentation["order"]["value"], names[::-1])
        self.assertEqual(presentation["button"]["value"], "Convert")

        self.assertEqual(presentation["result_label"]["value"], "ASCII domain")
        self.assertFalse(presentation["wrap_result"]["value"])
        case = {
            "name": "Unicode",
            "inputs": {"s": "bücher.org"},
            "expectation": {"kind": "returns", "value": "xn--bcher-kva.org"},
        }
        with self.open_form(target) as (call, project, opened):
            opened["overrides"]["wrap_result"] = True
            with self.assertRaisesRegex(ValueError, "wrap_result"):
                self.tools["compare"](reopened, project, opened)
            change = {
                "target": 0,
                "revision": opened["revision"],
                "example_revision": opened.get("example_revision"),
                "edit": {"kind": "create", "id": "unicode", "case": case},
            }
            review = call("examplechange", **change)
            self.assertIn("Unicode", review["diff"])
            call("examplechange", **change, digest=review["digest"], acknowledged=True)
        examples = self.tools["check"](target)["examples"]["cases"]
        self.assertEqual(examples[0]["expectation"], case["expectation"])
        self.assertEqual(source.read_text(), preview)

    def test_generated_method_reopens_without_rewriting_receiver_or_examples(self):
        args = ("adapt", "pathlib.PurePath.joinpath", "--construct", "--result", "text")
        preview = self.cli(*args, "--preview")
        self.cli(*args)
        source = Path("pathlib_PurePath_joinpath.py")
        self.assertEqual(source.read_text(), preview)
        original = source.read_bytes()
        target = f"{source}:joinpath"
        core = self.tools["check"](target)
        self.assertEqual(
            [(f["name"], f["binding"], f["control"]) for f in core["fields"]],
            [
                ("new_args", "positional_or_keyword", "text"),
                ("other", "keyword_only", "text"),
            ],
        )
        edits = {
            "title": "Workshop paths",
            "fields": {"other": {"label": "Parts", "hint": "JSON array of names"}},
            "order": ["other", "new_args"],
            "result_label": "Joined path",
            "wrap_result": False,
        }
        with self.open_form(target) as (call, _, opened):
            draft = {"target": 0, "revision": opened["revision"], "overrides": edits}
            call("preview", **draft)
            review = call("review", **draft)
            self.assertIn("Joined path", review["diff"])
            self.assertEqual(list(Path().iterdir()), [source])
            call("save", digest=review["digest"], **draft)

        settings = source.with_suffix(".hug.toml")
        saved = settings.read_bytes()
        case = {
            "name": "Receipt",
            "inputs": {"new_args": '["workshop"]', "other": '["receipt.txt"]'},
            "expectation": {
                "kind": "returns",
                "value": str(Path("workshop", "receipt.txt")),
            },
        }
        with self.open_form(target) as (call, _, opened):
            self.assertEqual(opened["overrides"], edits)
            change = {
                "target": 0,
                "revision": opened["revision"],
                "example_revision": opened.get("example_revision"),
                "edit": {"kind": "create", "id": "receipt", "case": case},
            }
            plan = call("examplechange", **change)
            self.assertIn("Receipt", plan["diff"])
            self.assertEqual(settings.read_bytes(), saved)
            call("examplechange", **change, digest=plan["digest"], acknowledged=True)

        reopened = self.tools["check"](target)
        self.assertEqual(reopened["presentation"]["title"]["value"], edits["title"])
        (example,) = reopened["examples"]["cases"]
        for key in ("inputs", "expectation"):
            self.assertEqual(example[key], case[key])
        self.assertEqual(settings.read_bytes(), saved)
        self.assertEqual(source.read_bytes(), original)
        result = self.cli(
            "run", target, "--new-args", '["workshop"]', "--other", '["receipt.txt"]'
        )
        self.assertEqual(result.strip(), case["expectation"]["value"])
