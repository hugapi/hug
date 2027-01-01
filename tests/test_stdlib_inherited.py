"""Static, browse-only URL result properties from the bundled mixins."""

import ast
import unittest
from unittest.mock import patch

from hug._eligibility import permitted
from hug._explorer import Explorer

from hug import _stdlib


class URLResultProperties(unittest.TestCase):
    def test_concrete_properties_stay_browse_only(self):
        module = "urllib.parse"
        app = Explorer()
        with patch("hug._explorer.subprocess.run") as launch:
            catalog = app.request({"action": "describe", "module": module})
            forms = {s["name"]: s for s in catalog["symbols"]}
            for family in ("ParseResult", "SplitResult"):
                for suffix, scalar in (("", "str"), ("Bytes", "bytes")):
                    owner = family + suffix
                    for field, result in (("hostname", scalar), ("port", "int")):
                        name = owner + "." + field
                        with self.subTest(name=name):
                            form = forms[name]
                            self.assertEqual(form["kind"], "property")
                            self.assertEqual(
                                form["signature"], f"() -> {result} | None"
                            )
                            self.assertFalse(permitted(module, name))
                            reply = app.request(
                                {
                                    "action": "run",
                                    "module": module,
                                    "symbol": name,
                                    "values": {},
                                }
                            )
                            self.assertEqual(
                                reply.get("error"),
                                "Instance property. Read only.",
                                reply,
                            )
                    self.assertNotIn(owner + ".password", forms)
                    self.assertNotIn(owner + ".username", forms)
            launch.assert_not_called()
        self.assertNotIn("DefragResult.hostname", forms)

    def test_require_unshadowed_bundled_chain(self):
        stub = """
class _NetlocResultMixinBase(Generic[AnyStr]):
    @property
    def hostname(self) -> AnyStr | None: ...
class _NetlocResultMixinStr(_NetlocResultMixinBase[str], _ResultMixinStr):
    __slots__ = ()
class _SplitResultBase(NamedTuple, Generic[AnyStr]):
    netloc: AnyStr
class SplitResult(_SplitResultBase[str], _NetlocResultMixinStr):
    def geturl(self) -> str: ...
"""

        def read(text, provenance="typeshed"):
            symbols = {}
            _stdlib._merge(
                {"name": "urllib.parse"}, symbols, ast.parse(text), provenance, None
            )
            return symbols.get("SplitResult.hostname")

        self.assertEqual(read(stub)["method_owner"], "_NetlocResultMixinBase")
        self.assertIsNone(read(stub, "source"))
        self.assertIsNone(
            read(stub.replace("Base[str], _Result", "Base[bytes], _Result"))
        )
        self.assertIsNone(read(stub.replace("__slots__ = ()", "hostname = None")))
        self.assertIsNone(read(stub.replace("netloc:", "hostname:")))
