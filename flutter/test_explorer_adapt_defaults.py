"""Custom defaults and explicit arguments can have different types."""

import runpy
import tempfile
import unittest
from contextlib import chdir
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import Mock

from hug._explorer import Explorer
from hug._flutter_adapt import _parameters
from hug._flutter_explorer import _Session


class AdaptDefaultTests(unittest.TestCase):
    def test_default_type_comes_from_scalar_fallback_then_control(self):
        for control, original, expected, accepted, rejected in (
            ("text", "0", "integer", (71,), (True, 1.5, "71", None, [71])),
            ("text", "0.5", "number", (71, 1.5), (True, "71")),
            ("text", "False", "boolean", (True,), (1, "true")),
            ("text", "None", "string", ("blue",), (1, False)),
            ("number", "", "number", (71, 1.5), (False, "1")),
        ):
            field = {
                "name": "shade",
                "control": control,
                "default": original,
                "required": not original,
                "kind": "POSITIONAL_OR_KEYWORD",
            }
            form = {"parameters": [field]}
            for value in accepted:
                with self.subTest(original=original, value=value):
                    edited = _parameters(form, [], {"shade": value})
                    self.assertEqual(edited["parameters"][0]["default"], repr(value))
            for value in rejected:
                with (
                    self.subTest(original=original, value=value),
                    self.assertRaisesRegex(ValueError, f"shade.*JSON {expected}"),
                ):
                    _parameters(form, [], {"shade": value})
            self.assertEqual(field["default"], original)

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_image_fallback_and_explicit_text_survive_save(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        session = _Session(Explorer("PIL.Image.new"), workspace=Mock())
        session.respond({"action": "describe", "module": "PIL.Image"})

        def preview(text):
            return session.respond(
                {
                    "action": "adapt",
                    "module": "PIL.Image",
                    "symbol": "new",
                    "conversion": "raw",
                    "defaults": {"color": {"json": text}},
                }
            )

        refused = preview('"coral"')
        self.assertNotIn("review", refused)
        self.assertIn("JSON integer", refused["error"])
        self.assertIn("library default", refused["error"])
        self.assertNotIn("coral", refused["error"])
        draft = preview("71")
        saved = session.respond({"action": "save_adapt", "review": draft["review"]})
        source = Path(saved["saved"]).read_text()
        self.assertEqual(source, draft["source"])
        session.workspace.request.assert_not_called()

        new = runpy.run_path(saved["saved"])["new"]
        self.assertEqual(new("L", "[1,1]").getpixel((0, 0)), 71)
        self.assertEqual(new("L", "[1,1]", None).getpixel((0, 0)), 71)
        self.assertEqual(new("RGB", "[1,1]", "coral").getpixel((0, 0)), (255, 127, 80))
