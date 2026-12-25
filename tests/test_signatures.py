"""Public annotation handling across eager, stringized and deferred Python."""

# ruff: noqa: F821 - intentionally unavailable annotation names
import inspect
import sys
import unittest
from dataclasses import dataclass
from functools import partial, wraps
from typing import Annotated

from hug._signatures import shape, signature

COUNT = int


class SignatureTests(unittest.TestCase):
    def test_private_annotations_keep_binding_but_need_no_runtime_import(self):
        def action(
            count: "COUNT", /, *, _actor: "Missing", _state: "Missing" = None
        ) -> "COUNT":
            return count

        original = action.__annotations__.copy()
        sig = signature(action)
        self.assertIs(sig.parameters["count"].annotation, int)
        self.assertIs(sig.return_annotation, int)
        for name in ("_actor", "_state"):
            self.assertIs(sig.parameters[name].annotation, inspect.Parameter.empty)
        with self.assertRaises(TypeError):
            sig.bind(1)
        with self.assertRaises(TypeError):
            sig.bind(count=1, _actor="local")
        sig.bind(1, _actor="local")
        self.assertEqual(action.__annotations__, original)

    def test_future_strings_resolve_once_in_the_wrapped_function_namespace(self):
        calls = []

        def mark():
            calls.append("public")
            return "checked"

        scope = {"marker": mark, "Alias": int, "Annotated": Annotated}
        exec(  # noqa: S102 - separate trusted module with future annotations
            """from __future__ import annotations
def save(count: Annotated[Alias, marker()], _hidden: marker() = None) -> Alias:
    raise AssertionError("never run a handler for inspection")
""",
            scope,
        )

        @wraps(scope["save"])
        def wrapper(*args, **kwargs):
            return scope["save"](*args, **kwargs)

        shape(wrapper).bind(1)
        self.assertEqual(calls, [])
        result = signature(wrapper)
        self.assertEqual(
            result.parameters["count"].annotation, Annotated[int, "checked"]
        )
        self.assertIs(result.return_annotation, int)
        self.assertEqual(calls, ["public"])

    def test_partial_and_bound_method(self):
        class Reader:
            def read(self, first, value: "COUNT", _secret: "Unavailable" = None):
                return value

        sig = signature(partial(Reader().read, 0))
        self.assertEqual(list(sig.parameters), ["value", "_secret"])
        self.assertIs(sig.parameters["value"].annotation, int)

    def test_missing_public_string_still_fails(self):
        def invalid(value: "UnknownPublicType"):
            pass

        shape(invalid).bind(1)
        with self.assertRaises(NameError):
            signature(invalid)

    def test_explicit_signature_is_not_a_new_source_of_expressions(self):
        def fn(value):
            return value

        param = inspect.Parameter(
            "value", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation="unavailable()"
        )
        fn.__signature__ = inspect.Signature([param])
        self.assertEqual(signature(fn), fn.__signature__)

    @unittest.skipUnless(sys.version_info >= (3, 14), "deferred annotations")
    def test_deferred_constructor_and_private_argument(self):
        @dataclass
        class Item:
            value: int
            _private: TypeCheckingOnly = None

        def save(item: Item, _actor: TypeCheckingOnly = None):
            pass

        shape(Item).bind(value=1)
        sig = signature(save)
        self.assertIs(sig.parameters["item"].annotation, Item)
        self.assertIs(sig.parameters["_actor"].annotation, inspect.Parameter.empty)
