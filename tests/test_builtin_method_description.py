import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._object_description import describe
from hug._objects import ObjectSession, StaleSource

from hug import _stdlib


class BuiltinMethodTests(unittest.TestCase):
    def test_selected_declarations_match_catalog(self):
        catalog = {s["name"]: s for s in _stdlib.describe("builtins")["symbols"]}
        for key in (
            "list.index",
            "list.reverse",
            "str.replace",
            "dict.update",
            "bytes.translate",
        ):
            with self.subTest(key=key):
                self.assertEqual(_stdlib.method("builtins", key), catalog[key])
        self.assertIsNone(_stdlib.method("builtins", "str.maketrans"))
        self.assertIsNone(_stdlib.method("builtins", "list.missing"))

    def test_only_selected_method_needs_type_expansion(self):
        evidence = _stdlib._type_evidence
        with patch.object(evidence, "enrich", wraps=evidence.enrich) as enrich:
            _stdlib.method("builtins", "list.index")
        self.assertEqual(
            [s["name"] for s in enrich.call_args.args[0]["symbols"]], ["list.index"]
        )

    def test_fresh_review_after_override_edit_and_removal(self):
        session = ObjectSession()
        token = session.call("json", "loads", ["[]"], {}, approval="once")
        receiver = session.value(token)
        target = {"token": token, "name": "append"}

        def review():
            return describe(session, target)["revision"]

        def append(revision, approval):
            session.invoke(
                token, "append", [1], {}, approval=approval, revision=revision
            )

        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, HUG_STUB_PATH=root),
        ):
            original = review()
            stub = Path(root, "builtins.pyi")
            declaration = "class list:\n    def append(self, x: int, /) -> None: ...\n"
            stub.write_text(declaration)
            with self.assertRaises(StaleSource):
                append(original, "once")
            self.assertEqual(receiver, [])
            changed = review()
            append(changed, "session")
            stamp = stub.stat()
            stub.write_text(declaration.replace("int", "str"))
            os.utime(stub, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            with self.assertRaises(StaleSource):
                append(changed, None)
            edited = review()
            stub.unlink()
            with self.assertRaises(StaleSource):
                append(edited, "once")
            self.assertEqual(review(), original)
            with self.assertRaises(PermissionError):
                append(original, None)
            self.assertIs(session.value(token), receiver)
            self.assertEqual(receiver, [1])
