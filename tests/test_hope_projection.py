"""HOPE 317 regression at the boundary between live handles and public results."""

import inspect
import unittest
from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any


@dataclass
class ShippingLabel:
    token: str
    _internal: str


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._objects"),
    "requires installed Hug object sessions",
)
class SessionProjection(unittest.TestCase):
    def test_live_references_have_no_public_result_shape(self):
        from hug._objects import Ref

        from hug._projection import ProjectionError, compile_result

        marker = "fictional-reference"
        ref = Ref(marker)
        for annotation, value in (
            (inspect.Signature.empty, ref),
            (Any, {"items": [ref]}),
            (Ref, ref),
            (list[Ref], [ref]),
        ):
            with self.subTest(annotation=annotation):
                with self.assertRaises(ProjectionError) as error:
                    compile_result(annotation)(value)
                self.assertNotIn(marker, str(error.exception))

    def test_ordinary_application_field_names_are_unchanged(self):
        from hug._projection import compile_result

        label = ShippingLabel("parcel-81", "private")
        for annotation in (inspect.Signature.empty, ShippingLabel):
            with self.subTest(annotation=annotation):
                self.assertEqual(
                    compile_result(annotation)(label), {"token": "parcel-81"}
                )
