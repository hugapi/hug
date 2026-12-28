"""Exercise reviewed data-only inputs through the isolated explorer worker."""

import json
import unittest
import uuid

from hug._eligibility import permitted
from hug._explorer import Explorer


class StdlibWorkflows(unittest.TestCase):
    def invoke(self, module, symbol, **values):
        explorer = Explorer()
        explorer.request({"action": "describe", "module": module})
        return explorer.request(
            {"action": "run", "module": module, "symbol": symbol, "values": values}
        )

    def test_network_inputs_never_expand_hosts(self):
        for values, expected in [
            (["192.0.2.0/25", "192.0.2.128/25"], ["192.0.2.0/24"]),
            (["2001:db8::", "2001:db8::1"], ["2001:db8::/127"]),
            (["::/0", "2001:db8::1"], ["::/0"]),
        ]:
            reply = self.invoke(
                "ipaddress", "collapse_addresses", addresses=json.dumps(values)
            )
            self.assertEqual(reply.get("result"), expected, reply)
        reply = self.invoke(
            "ipaddress",
            "summarize_address_range",
            first="2001:db8::",
            last="2001:db8::ff",
        )
        self.assertEqual(reply.get("result"), ["2001:db8::/120"], reply)

    def test_bad_ranges_and_oversized_inputs(self):
        for items, reason in [
            (["192.0.2.0", "::1"], "either IPv4 or IPv6"),
            (["192.0.2.1/24"], "item 1"),
            (["::1%zone"], "item 1"),
            ([None], "item 1"),
            (["::"] * 257, "256"),
            ({}, "256"),
        ]:
            reply = self.invoke(
                "ipaddress", "collapse_addresses", addresses=json.dumps(items)
            )
            self.assertIn(reason, reply.get("error", ""), reply)
        reply = self.invoke(
            "ipaddress", "summarize_address_range", first="localhost", last="::1"
        )
        self.assertIn("first", reply["error"])

    def test_namespace_choices(self):
        for function in (uuid.uuid3, uuid.uuid5):
            reply = self.invoke(
                "uuid", function.__name__, namespace="DNS", name="example.org"
            )
            self.assertEqual(
                reply.get("result"),
                str(function(uuid.NAMESPACE_DNS, "example.org")),
                reply,
            )
        reply = self.invoke("uuid", "uuid5", namespace="getnode", name="example.org")
        self.assertIn("listed values", reply["error"])

    def test_reviewed_constructors_and_neighbors(self):
        for module, name in [
            ("calendar", "TextCalendar"),
            ("difflib", "SequenceMatcher"),
            ("graphlib", "TopologicalSorter"),
            ("io", "StringIO"),
            ("json.decoder", "JSONDecoder"),
            ("re", "compile"),
            ("struct", "Struct"),
            ("xml.etree.ElementTree", "Element"),
        ]:
            self.assertTrue(permitted(module, name))
            self.assertFalse(permitted(module, name + ".other"))
        for module, name in [
            ("io", "FileIO"),
            ("gzip", "open"),
            ("uuid", "getnode"),
            ("ctypes.macholib.dyld", "dyld_find"),
            ("email._encoded_words", "decode"),
            ("encodings.utf_16", "StreamReader.decode"),
            ("xml.etree.ElementTree", "parse"),
        ]:
            self.assertFalse(permitted(module, name))
        reply = self.invoke("io", "StringIO", initial_value="one\ntwo")
        self.assertEqual(reply.get("result"), ["one\n", "two"], reply)

    def test_fixed_encoding(self):
        for width in (16, 32):
            module = f"encodings.utf_{width}"
            reply = self.invoke(module, "IncrementalEncoder.encode", input="café")
            self.assertEqual(reply["bytes"]["hex"], "café".encode(f"utf-{width}").hex())
            reply = self.invoke(
                module,
                "IncrementalEncoder.encode",
                input="café",
                **{"new.errors": "unknown"},
            )
            self.assertIn("reviewed error handler", reply["error"])

    def test_http_enum_lookups(self):
        import http

        for operation, value, expected in [
            ("HTTPMethod.description", "GET", http.HTTPMethod.GET.description),
            ("HTTPStatus.phrase", "404", "Not Found"),
            ("HTTPStatus.description", "404", http.HTTPStatus.NOT_FOUND.description),
            ("HTTPStatus.is_informational", "100", True),
            ("HTTPStatus.is_success", "201", True),
            ("HTTPStatus.is_redirection", "301", True),
            ("HTTPStatus.is_client_error", "503", False),
            ("HTTPStatus.is_server_error", "503", True),
        ]:
            if operation.startswith("HTTPStatus.is_") and not hasattr(
                http.HTTPStatus, operation.split(".")[1]
            ):
                continue  # Status categories were added in Python 3.12.
            with self.subTest(operation=operation):
                reply = self.invoke("http", operation, **{"new.value": value})
                self.assertEqual(reply.get("result"), expected, reply)
        for values in [
            {"new.value": "999"},
            {"new.value": "200", "new.phrase": "replace"},
            {"new.value": "not a code"},
        ]:
            self.assertIn("error", self.invoke("http", "HTTPStatus.phrase", **values))
        self.assertFalse(permitted("http", "HTTPStatus"))
        self.assertFalse(permitted("http.client", "HTTPConnection.request"))
