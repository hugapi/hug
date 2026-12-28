"""The stdlib explorer authorizes exact operations, independently of stubs."""

import subprocess
import sys
import unittest

from hug import _eligibility


class EligibilityTests(unittest.TestCase):
    def test_isolated_worker_can_load_policy(self):
        command = (
            "import runpy, sys; "
            "allowed = runpy.run_path(sys.argv[1])['permitted']; "
            "assert allowed('math', 'sqrt') and not allowed('os', 'system')"
        )
        subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", command, _eligibility.__file__],
            check=True,
        )

    def test_review_is_for_the_exact_path(self):
        for module, symbol in (
            ("math", "sqrt"),
            ("datetime", "date"),
            ("datetime", "date.isoformat"),
            ("collections", "Counter.most_common"),
            ("pathlib", "PurePath.parts"),
            ("itertools", "chain.from_iterable"),
            ("itertools", "starmap"),
            ("itertools", "takewhile"),
            ("difflib", "diff_bytes"),
            ("builtins", "str.casefold"),
            ("os", "fsencode"),
            ("posixpath", "normpath"),
            ("socket", "inet_ntoa"),
            ("xml.sax.saxutils", "escape"),
            ("tarfile", "TarInfo.isdir"),
            ("io", "StringIO.getvalue"),
            ("urllib.robotparser", "RobotFileParser.can_fetch"),
        ):
            with self.subTest(module=module, symbol=symbol):
                self.assertTrue(_eligibility.permitted(module, symbol))
                self.assertFalse(_eligibility.permitted(module, symbol + ".other"))
                self.assertFalse(_eligibility.permitted("other." + module, symbol))

    def test_unreviewed_effects_and_traversal_are_denied(self):
        for module, symbol in (
            ("math", "future_public_export"),
            ("collections", "Counter.future_public_member"),
            ("math", "__loader__"),
            ("math", "sqrt.__call__"),
            ("math", "sqrt "),
            ("math", ["sqrt"]),
            (None, "sqrt"),
            ("builtins", "open"),
            ("builtins", "eval"),
            ("builtins", "exec"),
            ("builtins", "getattr"),
            ("builtins", "str.format"),
            ("operator", "call"),
            ("operator", "attrgetter"),
            ("io", "FileIO.read"),
            ("os", "getenv"),
            ("os", "system"),
            ("os", "remove"),
            ("posixpath", "exists"),
            ("pathlib", "Path.read_text"),
            ("pathlib", "Path.write_text"),
            ("array", "array.tofile"),
            ("array", "array.buffer_info"),
            ("traceback", "format_list"),
            ("subprocess", "run"),
            ("socket", "gethostbyname"),
            ("urllib.request", "urlopen"),
            ("urllib.robotparser", "RobotFileParser.read"),
            ("tarfile", "TarFile.extractall"),
            ("pickle", "loads"),
            ("doctest", "testmod"),
            ("logging", "basicConfig"),
            ("threading", "Thread.start"),
        ):
            with self.subTest(module=module, symbol=symbol):
                self.assertFalse(_eligibility.permitted(module, symbol))

    def test_ambient_defaults_and_discarded_mutations_stay_browse_only(self):
        for module, name in (
            ("argparse", "ArgumentParser.format_usage"),
            ("argparse", "ArgumentParser.format_help"),
            ("datetime", "date.today"),
            ("datetime", "datetime.timestamp"),
            ("datetime", "datetime.astimezone"),
            ("time", "localtime"),
            ("email.utils", "formatdate"),
            ("email.utils", "mktime_tz"),
            ("heapq", "_heapify_max"),
            ("decimal", "Context.clear_flags"),
            ("operator", "methodcaller"),
        ):
            with self.subTest(name=name):
                self.assertFalse(_eligibility.permitted(module, name))
        self.assertTrue(_eligibility.permitted("decimal", "Decimal.canonical"))

    def test_data_transforms_do_not_grant_adjacent_effects(self):
        for module, symbol in (
            ("configparser", "ConfigParser.read"),
            ("configparser", "RawConfigParser.read"),
            ("csv", "DictWriter.writerow"),
            ("http.cookiejar", "MozillaCookieJar.load"),
            ("http.cookiejar", "DefaultCookiePolicy.return_ok"),
            ("xml.sax.xmlreader", "XMLReader.parse"),
            ("xmlrpc.client", "ServerProxy"),
            ("plistlib", "dump"),
            ("encodings.uu_codec", "StreamReader"),
            ("encodings.undefined", "Codec.encode"),
            ("codecs", "getencoder"),
            ("uu", "decode"),
            ("operator", "call"),
            ("functools", "partial"),
            ("struct", "pack_into"),
            ("posixpath", "realpath"),
        ):
            with self.subTest(symbol=symbol):
                self.assertFalse(_eligibility.permitted(module, symbol))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        from hug._explorer import Explorer

        self.app = Explorer()

    def invoke(self, module, symbol, **values):
        self.app.request({"action": "describe", "module": module})
        return self.app.request(
            {"action": "run", "module": module, "symbol": symbol, "values": values}
        )

    def test_methods_accept_data_bearing_receivers(self):
        for module, name, fields, expected in [
            ("builtins", "bytes.hex", {"new.o": "é"}, "c3a9"),
            ("builtins", "bytearray.find", {"new.ints": "abc", "sub": "b"}, 1),
            (
                "builtins",
                "set.intersection",
                {"new.iterable": "[1,2]", "s": "[[2,3]]"},
                [2],
            ),
            ("builtins", "frozenset.copy", {"new.iterable": "[2,2]"}, [2]),
            ("builtins", "list.pop", {"new.iterable": "[1,2]"}, 2),
            ("collections", "deque.popleft", {"new.iterable": "[1,2]"}, 1),
        ]:
            with self.subTest(name):
                reply = self.invoke(module, name, **fields)
                self.assertEqual(reply.get("result"), expected, reply)
        self.assertFalse(_eligibility.permitted("builtins", "list.clear"))

    def test_worker_checks_codec_before_binding(self):
        reply = self.invoke(
            "builtins",
            "str.encode",
            **{"new.object": "hello", "encoding": "unreviewed"},
        )
        self.assertIn("reviewed encoding", reply["error"])

    def test_supplied_csv_records_preserve_missing_fields(self):
        result = self.invoke("csv", "DictReader", f='["sku,qty","p,2","q"]')
        self.assertEqual(
            result["result"], [{"sku": "p", "qty": "2"}, {"sku": "q", "qty": None}]
        )

    def test_configuration_preserves_text_until_a_conversion_is_selected(self):
        values = {
            "new.defaults": '{"qty":"0012"}',
            "section": "DEFAULT",
            "option": "qty",
        }
        raw = self.invoke("configparser", "RawConfigParser.get", **values)
        number = self.invoke("configparser", "RawConfigParser.getint", **values)
        self.assertEqual(raw["result"], "0012")
        self.assertEqual(number["result"], 12)
        values["new.defaults"] = '{"qty":"a dozen"}'
        self.assertIn(
            "error", self.invoke("configparser", "RawConfigParser.getint", **values)
        )

    def test_offsets_and_recovery(self):
        for offset, expected in (("2", "error"), ("1", "result")):
            reply = self.invoke(
                "struct",
                "Struct.unpack_from",
                **{"new.format": ">H", "buffer": "xAB", "offset": offset},
            )
            self.assertIn(expected, reply)
        self.assertEqual(reply["result"], [16706])

    def test_bounded_group_members(self):
        reply = self.invoke("itertools", "groupby", iterable="a" * 60)
        self.assertTrue(reply["truncated"])
        self.assertEqual(reply["result"], [["a", ["a"] * 50]])

    def test_invalid_domain_and_successful_encoding(self):
        self.assertIn(
            "error", self.invoke("encodings.idna", "Codec.encode", input="a..b")
        )
        reply = self.invoke("encodings.idna", "Codec.encode", input="café.test")
        self.assertEqual(reply["result"], ["b'xn--caf-dma.test'", 9])


class CodecInputTests(unittest.TestCase):
    def test_explicit_choices_and_defaults(self):
        for module, name, values in (
            ("codecs", "encode", {"obj": "Hi"}),
            ("codecs", "decode", {"encoding": "rot_13"}),
            ("codecs", "encode", {"encoding": "hex_codec", "errors": "strict"}),
            ("builtins", "bytes", {"encoding": "UTF_8", "errors": None}),
            ("builtins", "str.encode", {"encoding": "latin-1", "errors": "replace"}),
            ("email.header", "Header.encode", {"new.charset": "us-ascii"}),
            ("urllib.parse", "quote", {"encoding": None}),
            ("encodings", "normalize_encoding", {"encoding": "custom codec!"}),
            ("json", "loads", {"s": '{"encoding":"unknown"}'}),
        ):
            with self.subTest(name=name):
                _eligibility.validate_inputs(module, name, values)

    def test_unreviewed_codec_selectors_are_rejected_without_lookup(self):
        from unittest.mock import patch

        with patch("codecs.lookup") as lookup:
            for module, name, key, value in (
                ("codecs", "encode", "encoding", ""),
                ("codecs", "encode", "errors", ""),
                ("codecs", "encode", "encoding", "another_codec"),
                ("codecs", "decode", "encoding", "encodings.hex_codec"),
                ("builtins", "bytes.decode", "new.encoding", "custom"),
                ("builtins", "str.encode", "encoding", "rot_13"),
                ("builtins", "bytearray", "encoding", "utf-8\x00"),
                ("urllib.parse", "unquote", "encoding", "unicode–escape"),
                ("email.header", "Header", "charset", "arbitrary"),
                ("email.header", "Header.encode", "new.charset", "arbitrary"),
                ("email.charset", "Charset", "input_charset", "arbitrary"),
                (
                    "email.charset",
                    "Charset.body_encode",
                    "new.input_charset",
                    "arbitrary",
                ),
                (
                    "email.utils",
                    "collapse_rfc2231_value",
                    "fallback_charset",
                    "arbitrary",
                ),
                ("encodings.utf_8", "decode", "errors", "plugin"),
                ("email.header", "Header.encode", "new.errors", "plugin"),
            ):
                with (
                    self.subTest(name=name, key=key),
                    self.assertRaisesRegex(ValueError, key),
                ):
                    _eligibility.validate_inputs(module, name, {key: value})
            lookup.assert_not_called()

    def test_encoding_tokens_in_short_and_full_streams(self):
        import json
        import token

        def check(encoding, tail):
            tokens = [[token.ENCODING, encoding, *tail], [token.NAME, "x"]]
            _eligibility.validate_inputs(
                "tokenize", "untokenize", {"iterable": json.dumps(tokens)}
            )

        for tail in ([], [[0, 0], [0, 0], ""]):
            check("utf-8", tail)
            with self.assertRaisesRegex(ValueError, "ENCODING"):
                check("custom", tail)
