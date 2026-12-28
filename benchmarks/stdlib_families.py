"""Run supplemental data-only workflows through the installed stdlib explorer.

Keep these checks separate from the frozen selection in stdlib.py. Only the
explicit fixtures below execute. Use Python's own byte transformations as
oracles where platform library versions affect the representation.
"""

import bz2
import json
import plistlib
import sys
import zlib

from hug._explorer import Explorer


def cases():
    yield (
        "csv",
        "DictReader",
        {"f": '["fruit,qty","pear,2","lime,4"]'},
        [{"fruit": "pear", "qty": "2"}, {"fruit": "lime", "qty": "4"}],
    )
    yield (
        "itertools",
        "groupby",
        {"iterable": "[1,1,2,1]"},
        [[1, [1, 1]], [2, [2]], [1, [1]]],
    )
    yield "itertools", "tee", {"iterable": "[3,4]"}, [[3, 4], [3, 4]]
    yield "builtins", "slice.indices", {"new.stop": "-1", "len": "6"}, [0, 5, 1]
    yield (
        "builtins",
        "str.maketrans",
        {"x": '{"a":"A","-":null}'},
        {"97": "A", "45": None},
    )
    yield "builtins", "memoryview", {"obj": "é"}, [195, 169]
    for method, args, expected in (
        ("tolist", {}, [195, 169]),
        ("tobytes", {}, str(b"\xc3\xa9")),
        ("hex", {"sep": ":"}, "c3:a9"),
        ("cast", {"format": "b"}, [-61, -87]),
    ):
        yield "builtins", "memoryview." + method, {"new.obj": "é", **args}, expected
    yield "io", "BytesIO.getbuffer", {"new.initial_bytes": "abc"}, [97, 98, 99]
    yield "io", "BytesIO.read1", {"new.initial_bytes": "abc", "size": "2"}, "b'ab'"
    for symbol, field in (
        ("unpack_from", "format"),
        ("Struct.unpack_from", "new.format"),
    ):
        yield "struct", symbol, {field: ">H", "buffer": "xAB", "offset": "1"}, [16706]

    for method, value, expected in (
        ("get", "0012", "0012"),
        ("getboolean", "on", True),
        ("getint", "0012", 12),
        ("getfloat", "2.5", 2.5),
    ):
        yield (
            "configparser",
            "RawConfigParser." + method,
            {
                "new.defaults": json.dumps({"qty": value}),
                "section": "DEFAULT",
                "option": "Qty",
            },
            expected,
        )
    yield (
        "configparser",
        "ConfigParser.get",
        {
            "new.defaults": '{"unit":"kg","label":"Mass (%(unit)s)"}',
            "section": "DEFAULT",
            "option": "label",
        },
        "Mass (kg)",
    )

    maps = {"new.maps": '[{"a":1},{"a":2}]'}
    yield (
        "collections",
        "ChainMap.new_child",
        {**maps, "m": '{"a":3}'},
        "ChainMap({'a': 3}, {'a': 1}, {'a': 2})",
    )
    yield (
        "collections",
        "ChainMap.fromkeys",
        {"iterable": '["a"]'},
        "ChainMap({'a': None})",
    )
    yield "collections", "ChainMap.pop", {**maps, "key": "a"}, 1
    yield "collections", "ChainMap.popitem", maps, ["a", 1]
    yield "collections", "ChainMap.setdefault", {**maps, "key": "b", "default": "4"}, 4
    yield (
        "collections",
        "UserDict.get",
        {"new.iterable": '{"a":1}', "key": "b", "default": "2"},
        2,
    )

    yield "difflib", "IS_CHARACTER_JUNK", {"ch": "\t"}, True
    yield "difflib", "IS_LINE_JUNK", {"line": " # "}, True
    for name, suffix in (("group", ""), ("any", "*"), ("maybe", "?")):
        yield "tokenize", name, {"choices": '["cat","dog"]'}, "(cat|dog)" + suffix
    yield "json.encoder", "encode_basestring", {"s": "hé\n"}, '"hé\\n"'
    yield "json.encoder", "encode_basestring_ascii", {"s": "hé\n"}, '"h\\u00e9\\n"'
    yield "plistlib", "dumps", {"value": '{"qty":2}'}, str(plistlib.dumps({"qty": 2}))
    yield (
        "platform",
        "system_alias",
        {"system": "SunOS", "release": "5.10", "version": "v"},
        ["Solaris", "2.10", "v"],
    )
    yield "posixpath", "commonpath", {"paths": '["/a/b","/a/bb"]'}, "/a"
    yield "ntpath", "commonpath", {"paths": '["C:/a/b","C:/a/bb"]'}, "C:\\a"
    yield (
        "wsgiref.util",
        "shift_path_info",
        {"environ": '{"PATH_INFO":"/fruit/apple"}'},
        "fruit",
    )
    for field, check, domain in (
        ("allowed_domains", "is_not_allowed", "other.test"),
        ("blocked_domains", "is_blocked", "example.test"),
    ):
        values = {"new." + field: '["example.test"]'}
        yield "http.cookiejar", "DefaultCookiePolicy." + field, values, ["example.test"]
        yield (
            "http.cookiejar",
            "DefaultCookiePolicy." + check,
            {**values, "domain": domain},
            True,
        )

    yield (
        "xmlrpc.client",
        "Marshaller.dumps",
        {"values": "[5]"},
        "<params>\n<param>\n<value><int>5</int></value>\n</param>\n</params>\n",
    )
    yield (
        "xml.etree.ElementPath",
        "xpath_tokenizer",
        {"pattern": "a/b"},
        [["", "a"], ["/", ""], ["", "b"]],
    )
    for method, args, expected in (
        ("get", {"name": "qty", "alternative": "1"}, "1"),
        ("getLength", {}, 1),
        ("getNameByQName", {"name": "id"}, "id"),
        ("getNames", {}, ["id"]),
        ("getQNameByName", {"name": "id"}, "id"),
        ("getQNames", {}, ["id"]),
        ("getType", {"name": "id"}, "CDATA"),
        ("getValue", {"name": "id"}, "ab"),
        ("getValueByQName", {"name": "id"}, "ab"),
        ("items", {}, [["id", "ab"]]),
        ("keys", {}, ["id"]),
        ("values", {}, ["ab"]),
    ):
        yield (
            "xml.sax.xmlreader",
            "AttributesImpl." + method,
            {"new.attrs": '{"id":"ab"}', **args},
            expected,
        )

    yield "encodings.utf_7", "decode", {"input": "+AOk-"}, ["é", 5]
    yield "encodings.utf_8_sig", "encode", {"input": "a"}, [str(b"\xef\xbb\xbfa"), 1]
    yield (
        "encodings.idna",
        "Codec.encode",
        {"input": "café.test"},
        ["b'xn--caf-dma.test'", 9],
    )
    yield "encodings.punycode", "segregate", {"str": "café"}, ["b'caf'", ["é"]]
    yield (
        "encodings.punycode",
        "insertion_unsort",
        {"str": "café", "extended": '["é"]'},
        [423],
    )
    yield (
        "encodings.punycode",
        "generate_integers",
        {"baselen": "3", "deltas": "[423]"},
        "b'dma'",
    )
    yield "encodings.punycode", "Codec.encode", {"input": "café"}, ["b'caf-dma'", 4]
    yield "encodings.punycode", "Codec.decode", {"input": "caf-dma"}, ["café", 7]
    for encoding, letter in (
        ("cp1125", "й"),
        ("cp720", "ر"),
        ("cp858", "€"),
        ("koi8_t", "ц"),
        ("palmos", "é"),
    ):
        yield (
            "encodings." + encoding,
            "Codec.encode",
            {"input": letter},
            [str(letter.encode(encoding)), 1],
        )
        yield (
            "encodings." + encoding,
            "Codec.decode",
            {"input": "é", "errors": "replace"},
            ["é".encode().decode(encoding, "replace"), 2],
        )
    for encoding, text in (
        ("charmap", "é"),
        ("raw_unicode_escape", "☃"),
        ("unicode_escape", "☃"),
    ):
        yield (
            "encodings." + encoding,
            "Codec.encode",
            {"str": text},
            [str(text.encode(encoding)), 1],
        )
        data = "A" if encoding == "charmap" else r"\u2603"
        yield (
            "encodings." + encoding,
            "Codec.decode",
            {"data": data},
            [data.encode().decode(encoding), len(data)],
        )
    for encoding, output in (
        ("hex_codec", "436174"),
        ("base64_codec", "Q2F0\n"),
        ("quopri_codec", "Cat"),
    ):
        yield (
            "encodings." + encoding,
            "Codec.encode",
            {"input": "Cat"},
            [str(output.encode()), 3],
        )
        yield (
            "encodings." + encoding,
            "Codec.decode",
            {"input": output},
            ["b'Cat'", len(output)],
        )
    uu = "begin 666 <data>\n#0V%T\n \nend\n"
    yield "encodings.uu_codec", "uu_encode", {"input": "Cat"}, [str(uu.encode()), 3]
    yield "encodings.uu_codec", "uu_decode", {"input": uu}, ["b'Cat'", len(uu)]
    yield (
        "encodings.zlib_codec",
        "zlib_encode",
        {"input": "Cat"},
        [str(zlib.compress(b"Cat")), 3],
    )
    yield (
        "encodings.bz2_codec",
        "bz2_encode",
        {"input": "Cat"},
        [str(bz2.compress(b"Cat")), 3],
    )


def run():
    app = Explorer()
    rows = []
    for module, symbol, values, expected in cases():
        data = app.request({"action": "describe", "module": module})
        form = next((s for s in data.get("symbols", []) if s["name"] == symbol), None)
        reason = form["reason"] if form else data.get("error", "missing")
        enabled = bool(form and not reason)
        parameters = form["parameters"] if form else []
        reply = (
            app.request(
                {"action": "run", "module": module, "symbol": symbol, "values": values}
            )
            if enabled
            else {}
        )
        rows.append(
            {
                "module": module,
                "symbol": symbol,
                "values": values,
                "expected": expected,
                "enabled": enabled,
                "kind": form["kind"] if form else None,
                "signature": form["signature"] if form else None,
                "overloads": len(form.get("variants", ())) if form else 0,
                "inputs": {
                    field["name"]: {
                        "annotation": field["annotation"],
                        "control": field["control"],
                        "required": field["required"],
                    }
                    for field in parameters
                },
                "error": reply.get("error") if enabled else reason,
                "truncated": reply.get("truncated"),
                "result": reply.get("result"),
                "passed": "result" in reply
                and not reply["truncated"]
                and json.dumps(reply["result"], sort_keys=True)
                == json.dumps(expected, sort_keys=True),
            }
        )
    return {
        "python": sys.version,
        "cases": len(rows),
        "modules": len({r["module"] for r in rows}),
        "enabled": sum(r["enabled"] for r in rows),
        "passed": sum(row["passed"] for row in rows),
        "rows": rows,
    }


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(report["passed"] != report["cases"])
