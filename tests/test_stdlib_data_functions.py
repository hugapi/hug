"""Exercise each additional data function through the installed explorer."""

import json
import socket
import sys
import unittest

from hug._eligibility import permitted
from hug._explorer import Explorer


class DataFunctions(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def select(self, module):
        self.module = module
        self.app.request({"action": "describe", "module": module})

    def run_form(self, name, **values):
        return self.app.request(
            {"action": "run", "module": self.module, "symbol": name, "values": values}
        )

    def check(self, name, expected, **values):
        with self.subTest(module=self.module, name=name):
            result = self.run_form(name, **values)
            self.assertNotIn("error", result)
            self.assertFalse(result["truncated"])
            self.assertEqual(result["result"], expected)

    def test_fixed_codecs(self):
        self.select("_codecs")
        # UTF-8 form controls can carry ASCII and NUL bytes, not arbitrary binary.
        for codec in (
            "ascii",
            "latin_1",
            "utf_7",
            "utf_8",
            "utf_16",
            "utf_16_be",
            "utf_16_le",
            "utf_32",
            "utf_32_be",
            "utf_32_le",
            "unicode_escape",
            "raw_unicode_escape",
        ):
            value = "A" if codec == "ascii" else "é"
            self.check(codec + "_encode", [repr(value.encode(codec)), 1], str=value)
            if codec.startswith(("utf_16", "utf_32")):
                order = sys.byteorder if codec in ("utf_16", "utf_32") else None
                encoding = (
                    codec + ("_le" if order == "little" else "_be") if order else codec
                )
                data = "A".encode(encoding).decode("ascii")
            else:
                data = "A"
            self.check(codec + "_decode", ["A", len(data)], data=data)
            if codec in ("utf_16", "utf_32"):
                self.check(codec + "_ex_decode", ["A", len(data), 0], data=data)
        self.check("escape_encode", [repr(b"\\n"), 1], data="\n")
        self.check("escape_decode", [repr(b"\n"), 2], data=r"\n")
        self.assertIn(
            "UnicodeEncodeError", self.run_form("ascii_encode", str="é")["error"]
        )
        self.assertIn(
            "error handler",
            self.run_form("ascii_encode", str="é", errors="custom")["error"],
        )

    @unittest.skipUnless("audioop" in sys.stdlib_module_names, "requires audioop")
    def test_pcm(self):
        self.select("audioop")
        for name, expected in (
            ("avg", 65),
            ("avgpp", 2),
            ("cross", 0),
            ("max", 67),
            ("maxpp", 2),
            ("minmax", [65, 67]),
            ("rms", 65),
            ("reverse", repr(b"BACA")),
            ("alaw2lin", repr(b"\xfe" * 4)),
            ("ulaw2lin", repr(b"\xf8\xf9\xf8\xf9")),
            ("lin2alaw", repr(b"\xa5" * 4)),
            ("lin2ulaw", repr(b"\x8f" * 4)),
        ):
            self.check(name, expected, fragment="ACAB", width="1")
        self.check("add", repr(b"BB"), fragment1="!!", fragment2="!!", width="1")
        self.check("bias", repr(b"BC"), fragment="AB", width="1", bias="1")
        self.check("byteswap", repr(b"BA"), fragment="AB", width="2")
        self.check("getsample", 66, fragment="AB", width="1", index="1")
        self.check("mul", repr(b"BB"), fragment="!!", width="1", factor="2")
        self.check(
            "lin2lin",
            repr((65 << 8).to_bytes(2, sys.byteorder)),
            fragment="A",
            width="1",
            newwidth="2",
        )
        self.check(
            "tomono", repr(b"AC"), fragment="ABCD", width="1", lfactor="1", rfactor="0"
        )
        self.check(
            "tostereo",
            repr(b"AABB"),
            fragment="AB",
            width="1",
            lfactor="1",
            rfactor="1",
        )
        self.check("findmax", 1, fragment="AABB", length="1")
        self.check("findfit", [0, 1.0], fragment="AABB", reference="AABB")
        self.check("findfactor", 1.0, fragment="AABB", reference="AABB")
        self.assertIn("error", self.run_form("avg", fragment="A", width="2"))

    def test_punycode(self):
        self.select("encodings.punycode")
        self.check("selective_len", 5, str="bücher", max="128")
        self.check(
            "selective_find", [1, 1], str="bücher", char="ü", index="-1", pos="-1"
        )
        self.check("generate_generalized_integer", repr(b"kva"), N="745", bias="72")
        self.check("adapt", 32, delta="500", first="false", numchars="2")

    def test_toml_fragments(self):
        self.select("tomllib._parser")
        self.check("parse_key", [4, ["a", "b"]], src="a.b = 1", pos="0")
        self.check("parse_key_part", [3, "key"], src="key = 1", pos="0")
        self.check("parse_literal_str", [5, "abc"], src="'abc'", pos="0")
        self.check("parse_one_line_basic_str", [5, "abc"], src='"abc"', pos="0")
        self.check(
            "parse_multiline_str",
            [9, "a\nb"],
            src="'''a\nb'''",
            pos="0",
            literal="true",
        )
        self.check("parse_hex_char", [4, "é"], src="00e9", pos="0", hex_len="4")
        self.check("parse_basic_str_escape", [2, "\n"], src=r"\n", pos="0")
        self.check("is_unicode_scalar_value", False, codepoint="55296")
        self.assertIn(
            "error", self.run_form("parse_literal_str", src="'unfinished", pos="0")
        )

    def test_text_analysis(self):
        self.select("inspect")
        lines = ["def f():\n", "    raise Exception()\n", "other = 2\n"]
        self.check("getblock", lines[:2], lines=json.dumps(lines))
        self.select("sqlite3.dbapi2")
        self.check("complete_statement", True, statement="SELECT ';';")
        self.check("complete_statement", False, statement="SELECT ';'")
        self.select("xml.parsers.expat")
        self.check("ErrorString", "no element found", code="3")
        if "cgi" in sys.stdlib_module_names:
            self.select("cgi")
            self.check(
                "parse_header",
                ["text/plain", {"charset": "utf-8"}],
                line="text/plain; charset=utf-8",
            )
        if self.app.modules.get("zipfile._path.glob", {}).get("available"):
            self.select("zipfile._path.glob")
            if sys.version_info < (3, 13):
                self.check("translate", r"[^/]*\.txt[/]?", pattern="*.txt")
            else:
                # The replacement method has no execution approval.
                self.assertFalse(permitted(self.module, "Translator.translate"))
                self.assertIn(
                    "error", self.run_form("Translator.translate", pattern="*.txt")
                )

    def test_protocol_constants(self):
        self.select("ssl")
        self.check("get_protocol_name", "PROTOCOL_TLS_CLIENT", protocol_code="16")
        self.select("socket")
        for name in ("CMSG_LEN", "CMSG_SPACE"):
            if hasattr(socket, name):
                self.check(name, getattr(socket, name)(5), length="5")

    def test_neighbors_stay_closed(self):
        for module, name in (
            ("_codecs", "lookup"),
            ("_codecs", "lookup_error"),
            ("cgi", "parse"),
            ("inspect", "getsource"),
            ("tomllib._parser", "load"),
            ("socket", "gethostname"),
            ("ssl", "get_server_certificate"),
            ("sqlite3.dbapi2", "connect"),
            ("zipfile", "is_zipfile"),
        ):
            with self.subTest(module=module, name=name):
                self.assertFalse(permitted(module, name))

    def test_gzip_round_trip_requires_an_explicit_timestamp(self):
        import gzip

        self.select("gzip")
        for mtime in ({}, {"mtime": None}):
            self.assertIn("error", self.run_form("compress", data="café", **mtime))
        packed = self.run_form("compress", data="café", mtime="0", compresslevel="6")
        data = packed["bytes"]["hex"]
        self.assertEqual(
            bytes.fromhex(data), gzip.compress("café".encode(), 6, mtime=0)
        )
        self.check("decompress", repr("café".encode()), data=data)
        self.assertIn("BadGzipFile", self.run_form("decompress", data="4142")["error"])
        self.assertFalse(permitted("gzip", "GzipFile.read"))

    def test_signed_integer_bytes_without_unpickling(self):
        self.select("pickle")
        self.check("encode_long", repr(b"\x00\xff"), x="-256")
        self.check("decode_long", -256, data="00 ff")
        self.check("decode_long", 255, data="ff00")
        self.assertIn("hexadecimal", self.run_form("decode_long", data="0x")["error"])
        self.assertIn("1024", self.run_form("decode_long", data="ff" * 1025)["error"])
        self.assertFalse(permitted("pickle", "loads"))
        self.assertFalse(permitted("pickle", "Unpickler.load"))

    def test_literal_header_quoting_and_metadata(self):
        self.select("email._header_value_parser")
        self.check("quote_string", '"null"', value="null")
        self.check("make_quoted_pairs", r"a\"b", value='a"b')
        self.check("make_parenthesis_pairs", r"a\(b\)", value="a(b)")
        self.assertFalse(permitted(self.module, "get_encoded_word"))
        self.select("importlib.metadata._collections")
        self.check("Pair.parse", ["left", "a=b"], text=" left = a=b ")
        self.assertIn("error", self.run_form("Pair.parse", text="missing separator"))

    def test_fixed_multibyte_round_trips(self):
        # Each fixture uses a non-ASCII character and its literal wire bytes.
        # Exercise regional differences, supplementary planes and shift states.
        for encoding, text, wire in (
            ("big5", "臺", "bb4f"),
            ("big5hkscs", "黄", "8bf6"),
            ("cp932", "髙", "eee0"),
            ("cp949", "갂", "8141"),
            ("cp950", "€", "a3e1"),
            ("euc_jis_2004", "俱", "aea1"),
            ("euc_jisx0213", "𠀋", "aea2"),
            ("euc_jp", "日", "c6fc"),
            ("euc_kr", "갂", "a4d4a4a1a4bfa4a2"),
            ("gb18030", "🐍", "9439ca37"),
            ("gb2312", "你", "c4e3"),
            ("gbk", "丂", "8140"),
            ("hz", "汉", "7e7b3a3a7e7d"),
            ("iso2022_jp", "日", "1b2442467c1b2842"),
            ("iso2022_jp_1", "丂", "1b24284430211b2842"),
            ("iso2022_jp_2", "黃", "1b2428437c5c1b2842"),
            ("iso2022_jp_2004", "俱", "1b2428512e211b2842"),
            ("iso2022_jp_3", "𠀋", "1b24284f2e221b2842"),
            ("iso2022_jp_ext", "ｱ", "1b2849311b2842"),
            ("iso2022_kr", "한", "1b2429430e47510f"),
            ("johab", "글", "8b69"),
            ("shift_jis", "本", "967b"),
            ("shift_jis_2004", "俱", "879f"),
            ("shift_jisx0213", "𠀋", "87a0"),
        ):
            self.select("encodings." + encoding)
            data = bytes.fromhex(wire)
            self.check("Codec.encode", [repr(data), len(text)], input=text)
            self.check("Codec.decode", [text, len(data)], input=wire)

    def test_multibyte_failures_and_boundaries(self):
        self.select("encodings.shift_jis")
        for symbol, values, reason in (
            ("Codec.decode", {"input": "92"}, "UnicodeDecodeError"),
            ("Codec.decode", {"input": "123"}, "hexadecimal"),
            ("Codec.decode", {"input": "00" * 1025}, "1024"),
            ("Codec.encode", {"input": "🐍"}, "UnicodeEncodeError"),
            (
                "Codec.encode",
                {"input": "犬", "errors": "plugin"},
                "reviewed error handler",
            ),
            ("Codec.encode", {"input": "犬", "encoding": "other"}, "displayed fields"),
        ):
            with self.subTest(symbol=symbol, reason=reason):
                self.assertIn(reason, self.run_form(symbol, **values)["error"])
        self.check("Codec.decode", ["�", 1], input="92", errors="replace")
        for name in ("getregentry", "StreamReader.decode", "IncrementalEncoder.encode"):
            self.assertFalse(permitted(self.module, name))
        self.assertFalse(permitted("encodings.unreviewed", "Codec.encode"))

    def test_source_backed_legacy_character_maps(self):
        checked = 0
        for encoding, text, wire in (
            ("cp437", "─", "c4"),
            ("cp850", "ø", "9b"),
            ("cp1250", "Ł", "a3"),
            ("cp1251", "Я", "df"),
            ("cp1252", "€", "80"),
            ("cp1253", "Ω", "d9"),
            ("cp1254", "ğ", "f0"),
            ("cp1255", "ש", "f9"),
            ("cp1256", "ع", "da"),
            ("cp1257", "Ā", "c2"),
            ("cp1258", "đ", "f0"),
            ("iso8859_2", "č", "e8"),
            ("iso8859_15", "€", "a4"),
            ("koi8_r", "Я", "f1"),
            ("koi8_u", "Є", "b4"),
            ("mac_roman", "—", "d1"),
        ):
            module = "encodings." + encoding
            if not self.app.modules.get(module, {}).get("available"):
                continue  # Some distributions ship only bytecode for these tables.
            self.select(module)
            self.check("Codec.encode", [repr(bytes.fromhex(wire)), 1], input=text)
            self.check("Codec.decode", [text, 1], input=wire)
            self.assertFalse(permitted(module, "StreamReader.decode"))
            checked += 1
        if not checked:
            self.skipTest("No source-backed legacy character maps")
