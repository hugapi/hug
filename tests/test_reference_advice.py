"""Retained values bypass literal conversion. Hints never bind or reject them."""

import unittest
from unittest.mock import Mock

from hug._object_description import describe
from hug._object_suggestions import reference_types
from hug._objects import ObjectSession
from hug._tui_objects import Objects


class ReferenceAdvice(unittest.TestCase):
    def test_only_simple_concrete_annotations(self):
        self.assertEqual(
            reference_types("tuple[int, int] | None"), ["NoneType", "tuple"]
        )
        self.assertEqual(reference_types("float"), ["bool", "float", "int"])
        self.assertEqual(reference_types("typing.Optional[str]"), ["NoneType", "str"])
        for hint in (
            "",
            "Any",
            "str | Any",
            "Callable[[], bool]",
            "Missing",
            "f()",
            "list | Iterable[str]",
            "Literal[1, 2]",
            "(" * 2000,
        ):
            with self.subTest(hint=hint[:20]):
                self.assertFalse(reference_types(hint))

    def test_json_input_hint_and_authority_are_independent(self):
        session = ObjectSession()
        form = describe(session, {"module": "json", "name": "loads"})
        field = form["parameters"][0]
        self.assertEqual(field["reference_types"], ["bytearray", "bytes", "str"])
        self.assertFalse(form["has_grant"])
        with self.assertRaises(PermissionError):
            session.call("json", "loads", ["[]"], {}, revision=form["revision"])

    def test_warning_before_approval_preserves_reference_and_draft(self):
        view = Objects(Mock())
        view.module = "json"
        view.symbol = {"name": "loads", "signature": "(s)"}
        view.base = {"revision": "initial"}
        view.prepare()
        view.description = describe(
            ObjectSession(), {"module": "json", "name": "loads"}
        )
        view.objects = [{"token": "opaque", "label": "sales", "type": "list"}]
        screen = Mock(rows=[])
        screen.choose.side_effect = [0, 0]
        view.field(screen, bind=True)
        self.assertIn("str | bytes | bytearray", screen.message)
        self.assertIn("list", screen.message)
        review = "\n".join(view.call_review())
        self.assertIn("unchanged", review)
        self.assertNotIn("opaque", review)
        self.assertEqual(view.inputs()[0], [{"$ref": "opaque"}])
        view.objects[0]["type"] = "bytes"
        self.assertNotIn("unchanged", "\n".join(view.call_review()))
        view.workspace.request.assert_not_called()
