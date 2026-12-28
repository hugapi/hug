"""Reviewed inputs and expected displays shared by the two installed clients."""

import argparse
import json
from pathlib import Path

# Deliberately fixed examples. Never call arbitrary inventory items.
CASES = [
    ("math", "sqrt", {"x": "144"}, "12.0"),
    ("calendar", "isleap", {"year": "2024"}, "True"),
    ("statistics", "mean", {"data": "[10, 20, 30]"}, "20"),
    ("datetime", "date", {"year": "2024", "month": "2", "day": "29"}, "2024-02-29"),
    ("collections", "Counter", {"iterable": "aba"}, {"a": 2, "b": 1}),
    ("textwrap", "fill", {"text": "one two three", "width": "7"}, "one two\nthree"),
    (
        "json",
        "loads",
        {"s": '{"count":2,"items":[1,3]}'},
        {"count": 2, "items": [1, 3]},
    ),
    ("pathlib", "PurePath", {"args": '["one","two"]'}, "one/two"),
    (
        "itertools",
        "combinations",
        {"iterable": "ABC", "r": "2"},
        [["A", "B"], ["A", "C"], ["B", "C"]],
    ),
    ("html", "escape", {"s": "<p>"}, "&lt;p&gt;"),
    ("keyword", "iskeyword", {"s": "while"}, "True"),
    ("operator", "add", {"a": "12", "b": "13"}, "25"),
    ("colorsys", "rgb_to_hsv", {"r": "1", "g": "0", "b": "0"}, [0.0, 1.0, 1.0]),
    ("fractions", "Fraction", {"numerator": "3/9"}, "1/3"),
    ("decimal", "Decimal", {"value": "42"}, "42"),
    ("heapq", "nlargest", {"n": "2", "iterable": "[1,5,3]"}, [5, 3]),
    ("ipaddress", "ip_address", {"address": "2001:0db8::1"}, "2001:db8::1"),
    ("re", "findall", {"pattern": "[0-9]+", "string": "cat12dog34"}, ["12", "34"]),
    ("shlex", "split", {"s": 'hello "two words"'}, ["hello", "two words"]),
    ("string", "capwords", {"s": "hELLO world"}, "Hello World"),
    ("struct", "calcsize", {"format": ">II"}, "8"),
    ("urllib.parse", "quote", {"string": "a b"}, "a%20b"),
    ("bisect", "bisect_left", {"a": "[1,4,9]", "x": "5"}, "2"),
    (
        "difflib",
        "get_close_matches",
        {"word": "apl", "possibilities": '["apple","zoo"]'},
        ["apple"],
    ),
    ("fnmatch", "fnmatch", {"name": "file.py", "pat": "*.py"}, "True"),
]
METHOD = (
    "datetime",
    "date.isoformat",
    {"new.year": "2026", "new.month": "12", "new.day": "28"},
    "2026-12-28",
)

# Keep the original coverage denominator and exercise conversions separately.
CONVERSIONS = [
    ("decimal", "Decimal", {"value": "0.1"}, "0.1"),
    ("urllib.parse", "quote", {"string": "2024"}, "2024"),
    ("re", "findall", {"pattern": "1", "string": "111"}, ["1", "1", "1"]),
    ("base64", "b64encode", {"s": "é"}, "b'w6k='"),
]

# Frozen before expanding local execution eligibility. Each row adds one module.
# Inputs are literal widget values. The expected display is independent of Hug.
EXTENDED = [
    ("cmath", "phase", {"z": "1"}, "0.0"),
    ("csv", "reader", {"csvfile": '["a,b","1,2"]'}, [["a", "b"], ["1", "2"]]),
    (
        "email.utils",
        "parseaddr",
        {"addr": "Ada <ada@example.org>"},
        ["Ada", "ada@example.org"],
    ),
    ("locale", "normalize", {"localename": "C"}, "C"),
    ("pprint", "pformat", {"object": '{"x":3}'}, "{'x': 3}"),
    ("quopri", "encodestring", {"s": "a=b"}, "b'a=3Db'"),
    ("time", "gmtime", {"seconds": "0"}, [1970, 1, 1, 0, 0, 0, 3, 1, 0]),
    ("tomllib", "loads", {"s": "count = 4"}, {"count": 4}),
    (
        "uuid",
        "UUID",
        {"hex": "12345678123456781234567812345678"},
        "12345678-1234-5678-1234-567812345678",
    ),
    ("zlib", "crc32", {"data": "123456789"}, "3421780262"),
    ("unicodedata", "name", {"chr": "A"}, "LATIN CAPITAL LETTER A"),
    ("binascii", "hexlify", {"data": "Hi"}, "b'4869'"),
    ("stringprep", "in_table_c12", {"code": "A"}, "False"),
    ("argparse", "Namespace", {"kwargs": '{"count":3}'}, "Namespace(count=3)"),
    (
        "array",
        "array.tolist",
        {"new.typecode": "i", "new.initializer": "[1,2,3]"},
        [1, 2, 3],
    ),
    ("ast", "literal_eval", {"node_or_string": "(1, 2)"}, [1, 2]),
    ("asyncio", "iscoroutine", {"obj": "42"}, "False"),
    ("builtins", "sorted", {"iterable": "[3,1,2]"}, [1, 2, 3]),
    ("codecs", "encode", {"obj": "hello"}, "b'hello'"),
    ("configparser", "RawConfigParser.sections", {}, []),
    ("copy", "deepcopy", {"x": '{"a":[2]}'}, {"a": [2]}),
    ("curses.ascii", "isdigit", {"c": "7"}, "True"),
    ("dataclasses", "is_dataclass", {"obj": "3"}, "False"),
    ("doctest", "DocTestParser.get_examples", {"string": "plain text"}, []),
    ("email.base64mime", "header_length", {"bytearray": "abc"}, "4"),
    (
        "email.charset",
        "Charset.get_output_charset",
        {"new.input_charset": "utf-8"},
        "utf-8",
    ),
    ("email.header", "decode_header", {"header": "Hello"}, [["Hello", None]]),
    ("email.message", "Message.get_content_type", {}, "text/plain"),
    ("email.quoprimime", "header_decode", {"s": "hello_world"}, "hello world"),
    ("encodings", "normalize_encoding", {"encoding": "UTF-8"}, "UTF_8"),
    ("encodings.base64_codec", "base64_decode", {"input": "SGk="}, ["b'Hi'", 4]),
    ("encodings.hex_codec", "hex_encode", {"input": "Hi"}, ["b'4869'", 2]),
    ("encodings.idna", "ToASCII", {"label": "café"}, "b'xn--caf-dma'"),
    ("encodings.punycode", "punycode_encode", {"text": "café"}, "b'caf-dma'"),
    ("encodings.quopri_codec", "quopri_decode", {"input": "a=3Db"}, ["b'a=b'", 5]),
    ("encodings.rot_13", "Codec.encode", {"input": "hello"}, ["uryyb", 5]),
    ("genericpath", "commonprefix", {"m": '["flower","flour"]'}, "flo"),
    (
        "getopt",
        "getopt",
        {"args": '["-a","tail"]', "shortopts": "a"},
        [[["-a", ""]], ["tail"]],
    ),
    ("gettext", "NullTranslations.gettext", {"message": "Hello"}, "Hello"),
    ("glob", "escape", {"pathname": "*.py"}, "[*].py"),
    (
        "graphlib",
        "TopologicalSorter.static_order",
        {"new.graph": '{"B":["A"]}'},
        ["A", "B"],
    ),
    ("hmac", "compare_digest", {"a": "cat", "b": "dog"}, "False"),
    ("html.parser", "HTMLParser.get_starttag_text", {}, "None"),
    ("http.cookies", "BaseCookie.output", {"new.input": "a=1"}, "Set-Cookie: a=1"),
    ("imaplib", "Int2AP", {"num": "16"}, "b'BA'"),
    ("importlib.util", "resolve_name", {"name": ".sub", "package": "demo"}, "demo.sub"),
    ("inspect", "cleandoc", {"doc": "   Hello"}, "Hello"),
    ("io", "StringIO.getvalue", {"new.initial_value": "hello"}, "hello"),
    ("json.decoder", "JSONDecoder.decode", {"s": "[1,2]"}, [1, 2]),
    ("json.encoder", "JSONEncoder.encode", {"o": "[1,2]"}, "[1, 2]"),
    ("logging", "getLevelName", {"level": "20"}, "INFO"),
    ("lzma", "is_check_supported", {"check_id": "1"}, "True"),
    ("mailbox", "MaildirMessage.get_flags", {}, ""),
    ("ntpath", "splitdrive", {"p": "C:/demo"}, ["C:", "/demo"]),
    ("nturl2path", "url2pathname", {"url": "a%20b"}, "a b"),
    ("os", "fsencode", {"filename": "demo"}, "b'demo'"),
    ("posixpath", "normpath", {"path": "a/../b"}, "b"),
    ("queue", "Queue.empty", {}, "True"),
    ("random", "Random.randint", {"new.x": "seed", "a": "3", "b": "3"}, "3"),
    ("reprlib", "repr", {"x": "abc"}, "'abc'"),
    ("sched", "scheduler.empty", {}, "True"),
    ("smtplib", "quoteaddr", {"addrstring": "a@example.org"}, "<a@example.org>"),
    ("socket", "inet_ntoa", {"packed_ip": "ABCD"}, "65.66.67.68"),
    ("ssl", "cert_time_to_seconds", {"cert_time": "Jan  1 00:00:00 1970 GMT"}, "0"),
    ("stat", "filemode", {"mode": "33188"}, "-rw-r--r--"),
    ("tarfile", "TarInfo.isdir", {"new.name": "readme"}, "False"),
    ("threading", "Event.is_set", {}, "False"),
    ("token", "ISTERMINAL", {"x": "1"}, "True"),
    ("tokenize", "untokenize", {"iterable": '[[1,"abc"]]'}, "abc "),
    (
        "traceback",
        "format_list",
        {"extracted_list": '[["sample.py",2,"f","pass"]]'},
        ['  File "sample.py", line 2, in f\n    pass\n'],
    ),
    ("types", "SimpleNamespace", {"kwargs": '{"count":2}'}, "namespace(count=2)"),
    ("typing", "get_args", {"tp": "42"}, []),
    ("unittest.util", "safe_repr", {"obj": "abc"}, "'abc'"),
    (
        "urllib.request",
        "unwrap",
        {"url": "<URL:https://example.org>"},
        "https://example.org",
    ),
    (
        "urllib.robotparser",
        "RobotFileParser.can_fetch",
        {"useragent": "demo", "url": "/"},
        "False",
    ),
    ("wsgiref.headers", "Headers.get", {"name": "X-Test"}, "None"),
    ("wsgiref.util", "guess_scheme", {"environ": '{"HTTPS":"on"}'}, "https"),
    (
        "xml.dom.minidom",
        "Element.hasAttribute",
        {"new.tagName": "item", "name": "id"},
        "False",
    ),
    (
        "xml.etree.ElementTree",
        "QName",
        {"text_or_uri": "urn:test", "tag": "item"},
        "{urn:test}item",
    ),
    ("xml.sax.saxutils", "escape", {"data": "a & b"}, "a &amp; b"),
    ("xml.sax.xmlreader", "InputSource.getSystemId", {"new.system_id": "demo"}, "demo"),
    ("xmlrpc.client", "escape", {"s": "<x>"}, "&lt;x&gt;"),
]


# Direct, opt-in checks. Each target imports a separately installed dependency.
INSTALLED = {
    "idna.encode": ("s", "café.example", "b'xn--caf-dma.example'"),
    "humanize.intcomma": ("value", "1234567", "1,234,567"),
    "packaging.version.parse": ("version", "1.0RC1", "1.0rc1"),
}

# Separate from the frozen denominator. Re-select members in the same module,
# verifying that each visible new.* field still holds the constructor input.
RECEIVERS = [
    ("datetime", "date", {"year": "2024", "month": "2", "day": "29"}, "2024-02-29"),
    (
        "collections",
        "Counter",
        {"iterable": '["red","blue","red"]'},
        {"red": 2, "blue": 1},
    ),
    ("pathlib", "PurePath", {"args": '["reports","trial.csv"]'}, "reports/trial.csv"),
]
# The initial editor follows the rendered order. A required method argument
# can precede optional constructor fields, even when those fields have drafts.
MEMBER_FOCUS = {
    "date.isoformat": "new.year",
    "Counter.most_common": "new.iterable",
    "PurePath.parts": "new.args",
    "PurePath.suffix": "new.args",
    "PurePath.with_suffix": "suffix",
}
MEMBERS = {
    "date": [("isoformat", {}, "2024-02-29")],
    "Counter": [("most_common", {"n": "1"}, [["red", 2]])],
    "PurePath": [
        ("parts", {}, ["reports", "trial.csv"]),
        ("suffix", {}, ".csv"),
        ("with_suffix", {"suffix": ".txt"}, "reports/trial.txt"),
    ],
}


def journeys(extended, receivers=False):
    if receivers:
        for case in RECEIVERS:
            yield "receiver-", case
        return
    for case in CASES + [METHOD]:
        yield "", case
    for case in CONVERSIONS:
        yield "conversion-", case
    if extended:
        for case in EXTENDED:
            yield "extended-", case


def display(expected):
    if isinstance(expected, str):
        return expected
    return json.dumps(expected, indent=2, ensure_ascii=False)


def run_checks(check, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument(
        "--installed",
        choices=INSTALLED,
        help="Run a trusted installed package instead of the standard library",
    )
    suite.add_argument(
        "--extended",
        action="store_true",
        help="Include frozen stretch probes and report browse-only entries",
    )
    suite.add_argument(
        "--receivers",
        action="store_true",
        help="Check constructor fields across methods and properties",
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    check(
        args.hug.resolve(strict=True),
        args.output.resolve(),
        args.extended,
        args.installed,
        args.receivers,
    )
