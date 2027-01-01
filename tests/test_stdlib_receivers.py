"""Data-bearing receivers in the isolated standard library explorer."""

import sys
import unittest

from hug._explorer import Explorer, _form

from hug import _eligibility


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def run_form(self, module, symbol, values):
        self.app.request({"action": "describe", "module": module})
        return self.app.request(
            {"action": "run", "module": module, "symbol": symbol, "values": values}
        )

    def check_results(self, cases):
        for module, symbol, values, expected in cases:
            with self.subTest(module=module, symbol=symbol):
                reply = self.run_form(module, symbol, values)
                self.assertEqual(reply.get("result"), expected, reply)

    def test_methods_on_supplied_data(self):
        request = {
            "new.url": "https://example.invalid/a",
            "new.headers": '{"Accept":"text/plain"}',
        }
        proxy = {"new.mapping": '{"tea":3}'}
        self.check_results(
            [
                (
                    "collections",
                    "deque.copy",
                    {"new.iterable": "[1,2,3]", "new.maxlen": "2"},
                    "deque([2, 3], maxlen=2)",
                ),
                (
                    "doctest",
                    "OutputChecker.check_output",
                    {"want": "2 + 2", "got": "4", "optionflags": "0"},
                    False,
                ),
                (
                    "reprlib",
                    "Repr.repr_list",
                    {"x": "[1,2]", "level": "2"}
                    if sys.version_info < (3, 12)
                    else {"new.maxlist": "1", "x": "[1,2]", "level": "2"},
                    "[1, 2]" if sys.version_info < (3, 12) else "[1, ...]",
                ),
                (
                    "string",
                    "Formatter.convert_field",
                    {"value": "tea", "conversion": "r"},
                    "'tea'",
                ),
                (
                    "string",
                    "Formatter.format_field",
                    {"value": "42", "format_spec": "04d"},
                    "0042",
                ),
                ("types", "MappingProxyType", {"mapping": '{"tea":3}'}, "{'tea': 3}"),
                ("types", "MappingProxyType.copy", proxy, {"tea": 3}),
                ("types", "MappingProxyType.get", {**proxy, "key": "tea"}, 3),
                (
                    "urllib.request",
                    "Request.get_method",
                    {**request, "new.data": "tea"},
                    "POST",
                ),
                (
                    "urllib.request",
                    "Request.header_items",
                    request,
                    [["Accept", "text/plain"]],
                ),
                ("zipfile", "ZipInfo.is_dir", {"new.filename": "images/"}, True),
            ]
        )
        self.assertIn(
            "images/",
            self.run_form("zipfile", "ZipInfo", {"filename": "images/"})["result"],
        )
        for name in ("HtmlDiff.make_table", "HtmlDiff.make_file"):
            reply = self.run_form(
                "difflib", name, {"fromlines": '["tea"]', "tolines": '["milk"]'}
            )
            self.assertIn("diff_sub", reply["result"])
            self.assertIn("milk", reply["result"])

    def test_derived_properties(self):
        self.check_results(
            [
                (
                    "array",
                    "array.itemsize",
                    {"new.typecode": "B", "new.initializer": "[1]"},
                    1,
                ),
                ("builtins", "complex.imag", {"new.real": "2+3j"}, 3),
                ("builtins", "memoryview.nbytes", {"new.obj": "é"}, 2),
                (
                    "csv",
                    "DictReader.fieldnames",
                    {"new.f": '["sku,qty","p,2"]'},
                    ["sku", "qty"],
                ),
                ("datetime", "timedelta.days", {"new.hours": "-1"}, -1),
                (
                    "email.headerregistry",
                    "Address.domain",
                    {"new.addr_spec": "tea@example.invalid"},
                    "example.invalid",
                ),
                (
                    "fractions",
                    "Fraction.numerator",
                    {"new.numerator": "6", "new.denominator": "8"},
                    3,
                ),
                (
                    "ipaddress",
                    "IPv4Address.is_loopback",
                    {"new.address": "127.0.0.1"},
                    True,
                ),
                (
                    "ipaddress",
                    "IPv6Address.ipv4_mapped",
                    {"new.address": "::ffff:192.0.2.1"},
                    "192.0.2.1",
                ),
                (
                    "ipaddress",
                    "IPv4Interface.with_netmask",
                    {"new.address": "192.0.2.1/24"},
                    "192.0.2.1/255.255.255.0",
                ),
                (
                    "ipaddress",
                    "IPv6Interface.ip",
                    {"new.address": "2001:db8::1/64"},
                    "2001:db8::1",
                ),
                (
                    "ipaddress",
                    "IPv4Network.is_global",
                    {"new.address": "10.0.0.0/8"},
                    False,
                ),
                (
                    "ipaddress",
                    "IPv6Network.is_site_local",
                    {"new.address": "fec0::/10"},
                    True,
                ),
                (
                    "pathlib",
                    "PurePath.suffixes",
                    {"new.args": '["a.tar.gz"]'},
                    [".tar", ".gz"],
                ),
                ("statistics", "NormalDist.variance", {"new.sigma": "3"}, 9),
                ("struct", "Struct.size", {"new.format": "!IH"}, 6),
                (
                    "uuid",
                    "UUID.version",
                    {"new.hex": "12345678-1234-4567-8234-567812345678"},
                    4,
                ),
            ]
        )
        self.assertIn(
            "error",
            self.run_form(
                "ipaddress", "IPv4Address.packed", {"new.address": "999.0.0.0"}
            ),
        )

    def test_neighbours_and_unreviewed_descriptors_stay_closed(self):
        for module, name in [
            ("types", "CodeType"),
            ("zipfile", "ZipInfo.from_file"),
            ("zipfile", "ZipFile"),
            ("urllib.request", "Request.set_proxy"),
            ("urllib.request", "urlopen"),
            ("string", "Formatter.get_field"),
            ("doctest", "DocTestRunner.run"),
            ("reprlib", "Repr.repr_instance"),
            ("difflib", "SequenceMatcher.set_seqs"),
            ("pathlib", "Path.parent"),
            ("uuid", "UUID.is_safe"),
            ("io", "FileIO.closefd"),
        ]:
            with self.subTest(name=name):
                self.assertFalse(_eligibility.permitted(module, name))
        symbol = {
            "name": "UUID.hex",
            "doc": "",
            "kind": "property",
            "parameters": [],
            "reason": "Restricted declaration.",
        }
        self.assertEqual(_form("uuid", symbol, {})["reason"], symbol["reason"])

    def test_reviewed_inherited_methods(self):
        self.check_results(
            [
                (
                    "datetime",
                    "datetime.weekday",
                    {"new.year": "2024", "new.month": "2", "new.day": "29"},
                    3,
                ),
                (
                    "pathlib",
                    "PureWindowsPath.as_posix",
                    {"new.args": '["C:/tea", "milk"]'},
                    "C:/tea/milk",
                ),
            ]
        )
