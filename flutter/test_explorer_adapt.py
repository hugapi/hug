"""Static review and exclusive creation through the private explorer bridge."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, patch

from hug._explorer import Explorer
from hug._flutter_explorer import _Session


class AdaptationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.session = _Session(Explorer("math.sqrt"), workspace=Mock())
        self.describe = {"action": "describe", "module": "math"}
        self.preview = dict(self.describe, action="adapt", symbol="sqrt")
        self.session.respond(self.describe)
        self.path = Path("math_sqrt.py")

    def save(self, draft, **extra):
        return self.session.respond(
            dict(action="save_adapt", review=draft["review"], **extra)
        )

    def test_no_run_on_preview_and_only_save_exact_review(self):
        with patch("hug._explorer.subprocess.run") as launch:
            first = self.session.respond(self.preview)
            self.assertFalse(self.path.exists())
            self.assertIn("error", self.save(first, source="unexpected"))
            draft = self.session.respond(dict(self.preview, conversion="text"))
            self.assertIn("_text(", draft["source"])
            self.assertEqual(self.save(draft)["saved"], self.path.name)
            self.assertEqual(self.path.read_text(), draft["source"])
            self.assertIn("error", self.save(draft))
            launch.assert_not_called()
        self.session.workspace.request.assert_not_called()

    def test_cancel_change_and_conflict(self):
        draft = self.session.respond(self.preview)
        self.session.respond(self.describe)
        self.assertIn("error", self.save(draft))
        draft = self.session.respond(self.preview)
        with patch("hug._adapt._render", return_value="different"):
            self.assertIn("changed", self.save(draft)["error"])
        self.assertFalse(self.path.exists())
        draft = self.session.respond(self.preview)
        self.path.write_text("keep")
        self.assertIn("exists", self.save(draft)["error"])
        self.assertEqual(self.path.read_text(), "keep")

    def test_reject_unlisted_target_or_conversion(self):
        for options in ({"symbol": "../sqrt"}, {"conversion": "arbitrary"}):
            self.assertIn("error", self.session.respond({**self.preview, **options}))
        self.assertFalse(list(Path.cwd().iterdir()))

    def test_custom_source_example_and_reopen_without_disclosing_local_edits(self):
        with patch("hug._explorer.subprocess.run") as launch:
            draft = self.session.respond(
                dict(
                    self.preview,
                    filename="roots.py",
                    function="root",
                    defaults={"x": 4.0},
                    example={"inputs": {"x": 9.0}, "expected": 3.0},
                )
            )
            self.assertIn("def root(x: float = 4.0)", draft["source"])
            self.assertIn("from math import sqrt as _call", draft["source"])
            self.assertIn("@hug.example(x=9.0).returns(3.0)", draft["source"])
            saved = self.save(draft)
            path = Path("roots.py")
            self.assertEqual(path.read_text(), draft["source"])
            reopen = {"action": "adapt", "reopen": saved["reopen"]}
            self.assertEqual(self.session.respond(reopen)["source"], draft["source"])
            self.assertIn(
                "error", self.session.respond(dict(reopen, filename="other.py"))
            )
            path.write_text("local private edits")
            reply = self.session.respond(reopen)
            self.assertIn("changed", reply["error"])
            self.assertNotIn("private", str(reply))
            path.unlink()
            path.symlink_to("elsewhere.py")
            Path("elsewhere.py").write_text(draft["source"])
            self.assertIn("error", self.session.respond(reopen))
            launch.assert_not_called()
        self.session.workspace.request.assert_not_called()

    def test_json_text_preserves_public_numbers_across_review_and_save(self):
        session = _Session(Explorer("math.isqrt"), workspace=Mock())
        session.respond(self.describe)
        request = dict(
            self.preview,
            symbol="isqrt",
            defaults={"n": {"json": "9007199254740993"}},
            example={
                "inputs_json": '{"n":9223372036854775807}',
                "expected_json": "3037000499.0",
            },
        )
        draft = session.respond(request)
        self.assertIn("n: int = 9007199254740993", draft["source"])
        self.assertIn(
            "@hug.example(n=9223372036854775807).returns(3037000499.0)",
            draft["source"],
        )
        result = session.respond({"action": "save_adapt", "review": draft["review"]})
        self.assertEqual(Path(result["saved"]).read_text(), draft["source"])
        session.workspace.request.assert_not_called()

    def test_raw_json_still_requires_public_scalars_and_valid_inputs(self):
        for changes in (
            {"defaults": {"x": {"json": "1e999"}}},
            {"defaults": {"x": {"json": True}}},
            {"defaults": {"x": {"json": "4", "other": 1}}},
            {"example": {"inputs_json": '{"x":9}', "expected_json": "1e999"}},
            {"example": {"inputs_json": '{"x":9}', "expected_json": "[]"}},
            {"example": {"inputs_json": "{}", "expected_json": "3"}},
            {"example": {"inputs_json": "[]", "expected_json": "3"}},
            {"example": {"inputs_json": '{"x":9}', "expected_json": 3}},
            {"example": {"inputs_json": "{", "expected_json": "3"}},
        ):
            with self.subTest(changes=changes):
                reply = self.session.respond({**self.preview, **changes})
                self.assertIn("error", reply)
                self.assertNotIn("review", reply)
        self.assertFalse(list(Path.cwd().iterdir()))

    def test_invalid_names_and_examples_never_write(self):
        for changes in (
            {"filename": "../app.py"},
            {"filename": "/tmp/a.py"},
            {"filename": "a.b.py"},
            {"filename": "math.py"},
            {"filename": "sitecustomize.py"},
            {"filename": "hug"},
            {"function": "for"},
            {"function": "_hidden"},
            {"function": "x(): pass #"},
            {"omit": ["x"]},
            {"defaults": {"x": True}},
            {"defaults": {"x": "print(1)"}},
            {"example": {"inputs": {}, "expected": 3}},
            {"example": {"inputs": {"x": 9}, "expected": []}},
            {"example": {"inputs": {"x": 9, "secret": "abc"}, "expected": 3}},
        ):
            with self.subTest(changes=changes):
                self.assertIn(
                    "error", self.session.respond({**self.preview, **changes})
                )
        self.assertFalse(list(Path.cwd().iterdir()))

    def test_omitted_input_does_not_shift_later_argument(self):
        session = _Session(Explorer("difflib.get_close_matches"), workspace=Mock())
        session.respond({"action": "describe", "module": "difflib"})
        reply = session.respond(
            {
                "action": "adapt",
                "module": "difflib",
                "symbol": "get_close_matches",
                "omit": ["n"],
                "defaults": {"cutoff": 0.8},
            }
        )
        self.assertIn("cutoff: float = 0.8", reply["source"])
        self.assertNotIn("n=n", reply["source"])
        self.assertIn("cutoff=cutoff", reply["source"])


if __name__ == "__main__":
    unittest.main()
