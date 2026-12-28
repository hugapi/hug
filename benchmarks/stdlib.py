"""Audit an installed Hug explorer. Only --exercise and --expanded invoke reviewed targets."""

import argparse
import ast
import json
import platform
import sys
from collections import Counter, defaultdict
from pathlib import Path

from hug import _stdlib, _stubs

CALLABLE = {"class", "method", "function", "classmethod", "staticmethod"}
SCALARS = {"str", "int", "float", "bool", "bytes", "None"}


def candidates(nodes, prefix=""):
    """Independent, deliberately broad denominator, even in conditional branches."""
    for node in nodes:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                continue
            decorators = {ast.unparse(d).split(".")[-1] for d in node.decorator_list}
            if decorators.intersection({"property", "setter", "deleter"}):
                continue
            yield prefix + node.name
            if isinstance(node, ast.ClassDef):
                yield from candidates(node.body, prefix + node.name + ".")
        elif isinstance(node, (ast.If, ast.Try, ast.ExceptHandler, ast.With)):
            yield from candidates(ast.iter_child_nodes(node), prefix)


def reference(row):
    if not row["available"]:
        return set()
    origin = row.get("file", row["origin"])
    source = Path(origin) if origin.endswith(".py") else None
    names = set()
    if source:
        names.update(candidates(ast.parse(source.read_bytes()).body))
    stub = _stubs.find_stub(row["name"], source)
    if stub:
        names.update(candidates(_stubs.parse_stub(stub).body))
    return names


def measure(symbols, expected, forms, enabled):
    """Use the same reference set before and after stubs, counting each name once."""
    counts = Counter(symbols=len(symbols), candidates=len(expected))
    missing = set(expected)
    for symbol in symbols:
        kind = symbol["kind"]
        counts[kind] += 1
        if symbol["reason"]:
            counts["read_only"] += 1
        if kind not in CALLABLE:
            continue
        name = symbol["name"]
        missing.discard(name)
        counts["callables"] += 1
        if not symbol["signature"]:
            counts["unresolved"] += 1
            continue
        counts["signatures"] += 1
        if kind == "class":
            counts["constructors"] += 1
        if symbol["overloads"]:
            counts["overloaded"] += 1
        if name in forms:
            counts["forms"] += 1
            if name in enabled:
                counts["enabled_forms"] += 1
        inputs = [p["annotation"] for p in symbol["parameters"]]
        counts["parameters"] += len(inputs)
        counts["annotated_parameters"] += sum(bool(a) for a in inputs)
        # The class name displayed as the constructor result is synthetic.
        result = symbol["returns"] if kind != "class" else ""
        if any(inputs) or result:
            counts["typed"] += 1
            if symbol["source"] != "source":
                counts["stub_typed"] += 1
        else:
            counts["untyped"] += 1
        if any(a and a not in SCALARS for a in inputs):
            counts["complex_inputs"] += 1
        if result and result not in SCALARS:
            counts["complex_outputs"] += 1
    counts["discovered_candidates"] = len(expected) - len(missing)
    return counts, sorted(missing)


def _controls(forms, declarations):
    """Count only descriptions retaining every required input."""
    complete = set()
    enabled = set()
    for form in forms:
        name = form["name"]
        fields = form["parameters"]
        required = {
            p["name"] for p in declarations[name]["parameters"] if p["required"]
        }
        if required <= {p["name"] for p in fields} and all(
            p.get("control") for p in fields
        ):
            complete.add(name)
            if not form["reason"]:
                enabled.add(name)
    return complete, enabled


def shape(symbol):
    if not symbol["signature"]:
        return "unresolved"
    fields = symbol["parameters"]
    if not fields:
        return "zero_input"
    kinds = {p["kind"] for p in fields}
    if kinds & {"VAR_POSITIONAL", "VAR_KEYWORD"}:
        return "variadic"
    if "KEYWORD_ONLY" in kinds:
        return "keyword_only"
    if "POSITIONAL_ONLY" in kinds:
        return "positional_only"
    return "ordinary"


UNREVIEWED = "Browse only. This operation has not been reviewed for local execution."


def review_profile(symbol, previews, forms, enabled):
    """Infer review work from default previews, never authority or effects."""
    if symbol["kind"] == "method":
        owner = symbol["name"].rpartition(".")[0]
        constructor = previews.get(owner)
        if not constructor or constructor["kind"] != "class":
            return "method.no_constructor_preview"
        if not constructor["signature"]:
            return "method.no_constructor_signature"
        if owner not in forms:
            return "method.incomplete_constructor_controls"
        if owner not in enabled:
            return "method.disabled_constructor"
        return "method.enabled_constructor"

    fields = symbol["parameters"]
    required = [p["annotation"] for p in fields if p["required"]]
    if not fields:
        return "zero_input"
    if not required:
        return "no_required_inputs"
    if not all(required):
        return "required_annotation_missing"
    if all(a in SCALARS for a in required):
        return "required_scalar_annotations"
    return "required_other_annotations"


def breakdown(symbols, previews, forms, enabled):
    """Partition callable paths by first unmet requirement in the default form."""
    counts = defaultdict(Counter)
    reasons = Counter()
    by_name = {f["name"]: f for f in previews}
    for symbol in symbols:
        name, kind = symbol["name"], symbol["kind"]
        if kind not in CALLABLE:
            continue
        form = by_name.get(name)
        if not symbol["signature"]:
            status = "no_signature"
        elif not form:
            status = "no_preview"
        elif name not in forms:
            status = "incomplete_controls"
        elif name in enabled:
            status = "enabled"
        elif symbol["reason"]:
            status = "declaration_restriction"
        else:
            status = "explorer_restriction"
        counts["all"][status] += 1
        counts["kind." + kind][status] += 1
        counts["shape." + shape(symbol)][status] += 1
        if symbol["overloads"]:
            counts["overloaded"][status] += 1
        if status != "enabled":
            reason = (form or symbol)["reason"] or status
            reasons[reason] += 1
            counts["unsupported"][status + ": " + reason] += 1
            if status == "explorer_restriction" and reason == UNREVIEWED:
                profile = review_profile(symbol, by_name, forms, enabled)
                counts["unreviewed"][profile] += 1
                counts["unreviewed.shape." + shape(symbol)][profile] += 1
    return counts, reasons


def audit(explorer):
    inventory = _stdlib.inventory()
    names = {row["name"] for row in inventory}
    listed = names
    if explorer:
        listed = {
            m["name"] for m in explorer.request({"action": "inventory"})["modules"]
        }
    modules = []
    totals = defaultdict(Counter)
    categories = defaultdict(Counter)
    errors = []
    for row in inventory:
        module = row["name"]
        detail = {k: row[k] for k in ("name", "kind", "available", "reason")}
        modules.append(detail)
        try:
            expected = reference(row)
            before = _stdlib.describe(module, use_stubs=False)
            after = _stdlib.describe(module)
            detail["reason"] = after["reason"]
            detail["diagnostics"] = after["diagnostics"]
            detail["unresolved_exports"] = [
                s["name"] for s in after["symbols"] if s["kind"] == "unknown"
            ]
            for label, view in (("source_only", before), ("with_stubs", after)):
                previews = []
                forms, enabled = set(), set()
                if explorer and row["available"]:
                    declarations = {s["name"]: s for s in view["symbols"]}
                    if label == "source_only":
                        from hug._explorer import _form

                        previews = [
                            _form(module, s, declarations) for s in view["symbols"]
                        ]
                    else:
                        page = explorer.request(
                            {"action": "describe", "module": module}
                        )
                        if page.get("error"):
                            errors.append({"name": module, "error": page["error"]})
                        previews = page.get("symbols", [])
                    forms, enabled = _controls(previews, declarations)
                counts, missing = measure(view["symbols"], expected, forms, enabled)
                if explorer:
                    groups, reasons = breakdown(
                        view["symbols"], previews, forms, enabled
                    )
                    detail[label + "_eligibility"] = groups
                    detail[label + "_reasons"] = reasons
                    for key, group in groups.items():
                        categories[label + "." + key].update(group)
                    categories[label + ".reasons"].update(reasons)
                    family = module.partition(".")[0]
                    for key in ("unsupported", "unreviewed"):
                        if key in groups:
                            categories[f"{label}.{key}.family.{family}"].update(
                                groups[key]
                            )
                    if counts["enabled_forms"]:
                        counts["enabled_modules"] = 1
                detail[label] = counts
                if label == "with_stubs":
                    detail["missing_candidates"] = missing
                totals[label].update(counts)
                totals[label + "." + row["kind"]].update(counts)
        except Exception as exc:  # noqa: BLE001 - audit every module despite failures
            # Keep the failed module in the report and make the command fail.
            errors.append({"name": module, "error": f"{type(exc).__name__}: {exc}"})
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "inventory": {
            "top_level": len(sys.stdlib_module_names),
            "missing": sorted(sys.stdlib_module_names - names),
            "missing_from_explorer": sorted(names - listed) if explorer else None,
            "available_listed": sum(
                m["available"] and m["name"] in listed for m in modules
            )
            if explorer
            else None,
            "total": len(inventory),
            "available": sum(m["available"] for m in modules),
            "by_kind": Counter(m["kind"] for m in modules),
            "unclassified": [
                m["name"] for m in modules if not m["available"] and not m["reason"]
            ],
            "available_without_symbols": [
                m["name"] for m in modules if m["available"] and m["reason"]
            ],
        },
        "denominators": {
            "candidates": "Union of public def/class names in source and filtered stubs, including conditional, non-exported and type-only definitions. Excludes private names, properties, inherited members, aliases and dynamic exports unless directly declared.",
            "signatures": "Discovered functions, classes and methods. Class signature requires an explicit constructor.",
            "typed": "Resolved signatures with at least one parameter or return annotation, including Any. Class result excluded.",
            "complex": "Annotated spellings outside str, int, float, bytes, bool and None. No alias expansion.",
            "forms": "Suggested signatures retaining all required inputs with controls for every displayed field. Source-only uses the same form builder. Optional object parameters can use defaults. enabled_forms also requires no read-only reason. Includes zero-input actions. No rendering or runtime guarantee.",
            "unsupported": "One first unmet status and observed preview reason per disabled callable, falling back to declaration reason when no preview exists and status for empty reasons.",
            "unreviewed": "Inferred profiles only for explicit unreviewed explorer restrictions. Methods grouped by matching class preview, others by required annotation spellings. Family is the first module component. No inference of safety or execution support.",
            "availability": "Located built-in, frozen module or file. Does not assert importability. Excludes arbitrary sys.path entries, zip archives, linked files and dynamic submodules.",
        },
        "forms_measured": explorer is not None,
        "totals": totals,
        "eligibility": categories,
        "rendering": None,
        "modules": modules,
        "errors": errors,
    }


def examples():
    """Fixed data-only examples. Never infer execution from inventory or stubs."""
    date = {"year": "2024", "month": "2", "day": "29"}
    cases = [
        ("math", "sqrt", {"x": "144"}, 12.0),
        ("calendar", "isleap", {"year": "2024"}, True),
        ("statistics", "mean", {"data": "[10,20,30]"}, 20),
        ("textwrap", "fill", {"text": "red blue", "width": "4"}, "red\nblue"),
        ("json", "loads", {"s": '{"a":[1,2]}'}, {"a": [1, 2]}),
        ("datetime", "date", date, "2024-02-29"),
        (
            "datetime",
            "date.isoformat",
            {"new." + k: v for k, v in date.items()},
            "2024-02-29",
        ),
        ("collections", "Counter", {"iterable": '["a","b","a"]'}, {"a": 2, "b": 1}),
        ("pathlib", "PurePath", {"args": '["a","b"]'}, str(Path("a", "b"))),
        ("pathlib", "PurePath.parts", {"new.args": '["a","b"]'}, ["a", "b"]),
        ("pathlib", "PurePath.as_posix", {"new.args": '["a","b"]'}, "a/b"),
        (
            "itertools",
            "combinations",
            {"iterable": "[1,2,3]", "r": "2"},
            [[1, 2], [1, 3], [2, 3]],
        ),
    ]
    return cases


def expanded_examples():
    """Keep this list independent of permissions and discovery, including failures."""
    return examples() + [
        ("base64", "b64encode", {"s": "abc"}, "b'YWJj'"),
        ("binascii", "hexlify", {"data": "hi"}, "b'6869'"),
        ("bisect", "bisect_left", {"a": "[1,3,5]", "x": "3"}, 1),
        ("calendar", "monthrange", {"year": "2024", "month": "2"}, [3, 29]),
        ("cmath", "polar", {"z": "2"}, [2.0, 0.0]),
        (
            "collections",
            "Counter.most_common",
            {"new.iterable": '["b","a","b"]'},
            [["b", 2], ["a", 1]],
        ),
        ("colorsys", "rgb_to_hsv", {"r": "1", "g": "0", "b": "0"}, [0.0, 1.0, 1.0]),
        ("csv", "reader", {"csvfile": '["a,b","1,2"]'}, [["a", "b"], ["1", "2"]]),
        (
            "datetime",
            "date.weekday",
            {"new.year": "2024", "new.month": "2", "new.day": "29"},
            3,
        ),
        ("decimal", "Decimal", {"value": "1.25"}, "1.25"),
        (
            "difflib",
            "get_close_matches",
            {"word": "cats", "possibilities": '["cat","dog"]'},
            ["cat"],
        ),
        (
            "email.utils",
            "parseaddr",
            {"addr": "Pat <pat@example.org>"},
            ["Pat", "pat@example.org"],
        ),
        ("fnmatch", "fnmatchcase", {"name": "abc.py", "pat": "*.py"}, True),
        ("fractions", "Fraction", {"numerator": "3", "denominator": "4"}, "3/4"),
        ("heapq", "nlargest", {"n": "2", "iterable": "[2,4,1]"}, [4, 2]),
        ("html", "escape", {"s": "a&b"}, "a&amp;b"),
        ("ipaddress", "ip_address", {"address": "192.0.2.1"}, "192.0.2.1"),
        ("itertools", "pairwise", {"iterable": "[1,2,4]"}, [[1, 2], [2, 4]]),
        ("json", "dumps", {"obj": "[1,2]"}, "[1, 2]"),
        ("keyword", "iskeyword", {"s": "class"}, True),
        ("locale", "normalize", {"localename": "C"}, "C"),
        ("math", "gcd", {"integers": "[12,18]"}, 6),
        ("operator", "add", {"a": "2", "b": "3"}, 5),
        ("pathlib", "PurePath.suffix", {"new.args": '["item.txt"]'}, ".txt"),
        ("pprint", "pformat", {"object": "[1,2]"}, "[1, 2]"),
        ("quopri", "decodestring", {"s": "a=20b"}, "b'a b'"),
        ("re", "findall", {"pattern": "[0-9]+", "string": "abc12d3"}, ["12", "3"]),
        ("shlex", "split", {"s": "a 'b c'"}, ["a", "b c"]),
        ("statistics", "median", {"data": "[1,4,5]"}, 4),
        ("string", "capwords", {"s": "red fox"}, "Red Fox"),
        ("stringprep", "in_table_a1", {"code": "A"}, False),
        ("struct", "calcsize", {"format": ">II"}, 8),
        ("textwrap", "shorten", {"text": "red fox jumps", "width": "9"}, "red [...]"),
        ("time", "gmtime", {"seconds": "0"}, [1970, 1, 1, 0, 0, 0, 3, 1, 0]),
        ("tomllib", "loads", {"s": "n = 2"}, {"n": 2}),
        ("unicodedata", "name", {"chr": "A"}, "LATIN CAPITAL LETTER A"),
        ("urllib.parse", "quote", {"string": "a b"}, "a%20b"),
        (
            "uuid",
            "UUID",
            {"hex": "12345678123456781234567812345678"},
            "12345678-1234-5678-1234-567812345678",
        ),
        ("zlib", "crc32", {"data": "abc"}, 891568578),
        (
            "argparse",
            "ArgumentParser.format_usage",
            {"new.prog": "demo"},
            "usage: demo [-h]\n",
        ),
        (
            "array",
            "array.tolist",
            {"new.typecode": "i", "new.initializer": "[2,4]"},
            [2, 4],
        ),
        ("ast", "literal_eval", {"node_or_string": "(3, 4)"}, [3, 4]),
        ("asyncio", "iscoroutine", {"obj": "42"}, False),
        ("builtins", "sorted", {"iterable": "[2,1]"}, [1, 2]),
        ("codecs", "encode", {"obj": "Hi"}, "b'Hi'"),
        (
            "configparser",
            "RawConfigParser.optionxform",
            {"optionstr": "MyKey"},
            "mykey",
        ),
        ("copy", "deepcopy", {"x": "[1,2]"}, [1, 2]),
        ("curses.ascii", "isdigit", {"c": "7"}, True),
        ("dataclasses", "is_dataclass", {"obj": "42"}, False),
        ("datetime", "date.fromisoformat", {"date_string": "2024-02-29"}, "2024-02-29"),
        (
            "doctest",
            "script_from_examples",
            {"s": ">>> 2 + 2\n4\n"},
            "2 + 2\n# Expected:\n## 4\n",
        ),
        ("email.base64mime", "body_encode", {"s": "abc"}, "YWJj\n"),
        (
            "email.charset",
            "Charset.get_output_charset",
            {"new.input_charset": "utf-8"},
            "utf-8",
        ),
        ("email.header", "decode_header", {"header": "Hello"}, [["Hello", None]]),
        ("email.message", "Message.get_content_type", {}, "text/plain"),
        (
            "email.parser",
            "Parser.parsestr",
            {"text": "Subject: Hi\n\nHello"},
            "Subject: Hi\n\nHello",
        ),
        ("email.quoprimime", "header_decode", {"s": "a_b"}, "a b"),
        ("encodings", "normalize_encoding", {"encoding": "utf-8"}, "utf_8"),
        ("encodings.ascii", "Codec.decode", {"data": "Hi"}, ["Hi", 2]),
        ("encodings.idna", "ToASCII", {"label": "café"}, "b'xn--caf-dma'"),
        ("encodings.latin_1", "Codec.decode", {"data": "A"}, ["A", 1]),
        ("encodings.rot_13", "Codec.encode", {"input": "abc"}, ["nop", 3]),
        ("encodings.utf_8", "decode", {"input": "é"}, ["é", 2]),
        ("encodings.utf_8_sig", "decode", {"input": "\ufeffhi"}, ["hi", 5]),
        ("genericpath", "commonprefix", {"m": '["stone","stop"]'}, "sto"),
        ("glob", "escape", {"pathname": "a*b"}, "a[*]b"),
        (
            "graphlib",
            "TopologicalSorter.static_order",
            {"new.graph": '{"b":["a"]}'},
            ["a", "b"],
        ),
        ("http.cookies", "BaseCookie.value_decode", {"val": "a"}, ["a", "a"]),
        ("importlib.util", "resolve_name", {"name": ".y", "package": "x"}, "x.y"),
        ("inspect", "isclass", {"object": "42"}, False),
        ("io", "StringIO.getvalue", {"new.initial_value": "Hi"}, "Hi"),
        ("json.decoder", "JSONDecoder.decode", {"s": "[3]"}, [3]),
        ("json.encoder", "JSONEncoder.encode", {"o": "[4]"}, "[4]"),
        ("logging", "getLevelName", {"level": "20"}, "INFO"),
        ("lzma", "is_check_supported", {"check_id": "1"}, True),
        ("ntpath", "splitdrive", {"p": "C:/demo"}, ["C:", "/demo"]),
        ("os", "fspath", {"path": "notes.txt"}, "notes.txt"),
        ("posixpath", "normpath", {"path": "a/../b"}, "b"),
        ("queue", "Queue.empty", {}, True),
        ("random", "Random.randrange", {"new.x": "seed", "start": "5", "stop": "6"}, 5),
        ("reprlib", "repr", {"x": "[1,2]"}, "[1, 2]"),
        ("socket", "inet_ntoa", {"packed_ip": "ABCD"}, "65.66.67.68"),
        ("ssl", "cert_time_to_seconds", {"cert_time": "Jan  1 00:00:00 1970 GMT"}, 0),
        (
            "string",
            "Formatter.parse",
            {"format_string": "Hi {name}"},
            [["Hi ", "name", "", None]],
        ),
        ("sys", "getdefaultencoding", {}, "utf-8"),
        ("threading", "Event.is_set", {}, False),
        ("token", "ISTERMINAL", {"x": "1"}, True),
        ("tokenize", "untokenize", {"iterable": '[[1,"hello"]]'}, "hello "),
        ("traceback", "format_list", {"extracted_list": "[]"}, []),
        ("typing", "get_args", {"tp": "3"}, []),
        (
            "unittest.util",
            "sorted_list_difference",
            {"expected": "[1,2]", "actual": "[2,3]"},
            [[1], [3]],
        ),
        ("wsgiref.headers", "Headers.keys", {}, []),
        ("wsgiref.util", "guess_scheme", {"environ": '{"HTTPS":"on"}'}, "https"),
        ("xml.sax.saxutils", "escape", {"data": "a&b"}, "a&amp;b"),
        ("xmlrpc.client", "escape", {"s": "<x>"}, "&lt;x&gt;"),
        (
            "bz2",
            "compress",
            {"data": "abc"},
            "b'BZh91AY&SYd\\x8c\\xbbs\\x00\\x00\\x00\\x01\\x008\\x00 \\x00!\\x98\\x19\\x84aw$S\\x85\\t\\x06H\\xcb\\xb70'",
        ),
        (
            "email.headerregistry",
            "Address",
            {"username": "sam", "domain": "example.org"},
            "sam@example.org",
        ),
        (
            "email.policy",
            "EmailPolicy.header_source_parse",
            {"sourcelines": '["Subject: Hi"]'},
            ["Subject", "Hi"],
        ),
        ("encodings.base64_codec", "base64_decode", {"input": "YWJj"}, ["b'abc'", 4]),
        ("encodings.hex_codec", "hex_encode", {"input": "Hi"}, ["b'4869'", 2]),
        ("encodings.punycode", "punycode_encode", {"text": "café"}, "b'caf-dma'"),
        ("encodings.quopri_codec", "quopri_decode", {"input": "a=20b"}, ["b'a b'", 5]),
        ("encodings.utf_16_be", "decode", {"input": "AB"}, ["䅂", 2]),
        ("encodings.utf_16_le", "decode", {"input": "AB"}, ["䉁", 2]),
        ("html.parser", "HTMLParser.get_starttag_text", {}, None),
        (
            "urllib.robotparser",
            "RobotFileParser.can_fetch",
            {"useragent": "Demo", "url": "https://example.org/"},
            False,
        ),
        (
            "xml.dom.minidom",
            "Element.hasAttribute",
            {"new.tagName": "demo", "name": "lang"},
            False,
        ),
        (
            "xml.etree.ElementTree",
            "Element.get",
            {
                "new.tag": "demo",
                "new.attrib": '{"lang":"en"}',
                "key": "lang",
                "default": "none",
            },
            "en",
        ),
        (
            "xml.sax.xmlreader",
            "InputSource.getSystemId",
            {"new.system_id": "demo"},
            "demo",
        ),
    ]


def exercise(explorer, cases=None):
    outcomes = []
    if cases is None:
        cases = examples()
    for module, symbol, values, expected in cases:
        page = explorer.request({"action": "describe", "module": module})
        form = next((s for s in page.get("symbols", []) if s["name"] == symbol), None)
        reply = {}
        if "error" in page:
            status = "description_error"
        elif not form:
            status = "missing_symbol"
        elif form["reason"]:
            status = "disabled"
        else:
            reply = explorer.request(
                {"action": "run", "module": module, "symbol": symbol, "values": values}
            )
            if "error" in reply:
                status = "run_error"
            elif reply.get("truncated"):
                status = "truncated"
            elif "result" not in reply or json.dumps(
                reply["result"], sort_keys=True
            ) != json.dumps(expected, sort_keys=True):
                status = "mismatch"
            else:
                status = "passed"
        outcomes.append(
            {
                "name": f"{module}.{symbol}",
                "module": module,
                "kind": form["kind"] if form else None,
                "values": values,
                "status": status,
                "passed": status == "passed",
                "expected": expected,
                "actual": reply.get("result"),
                "error": page.get("error")
                or (form and form["reason"])
                or reply.get("error"),
            }
        )
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exercise", action="store_true", help="run reviewed examples")
    mode.add_argument(
        "--expanded",
        action="store_true",
        help="include reviewed stretch examples, exit nonzero on gaps",
    )
    mode.add_argument("--static-only", action="store_true", help="skip explorer forms")
    args = parser.parse_args()
    explorer = None
    if not args.static_only:
        from hug._explorer import Explorer

        explorer = Explorer("stdlib")
    report = audit(explorer)
    cases = (
        expanded_examples() if args.expanded else examples() if args.exercise else []
    )
    outcomes = exercise(explorer, cases)
    report["execution"] = outcomes
    report["execution_summary"] = {
        "examples": len(outcomes),
        "by_status": Counter(row["status"] for row in outcomes),
        "modules": len({row["module"] for row in outcomes}),
        "passed_modules": len({row["module"] for row in outcomes if row["passed"]}),
    }
    json.dump(report, sys.stdout, sort_keys=True, indent=2)
    print()
    return int(
        bool(
            report["errors"]
            or any(not case["passed"] for case in report["execution"])
            or report["inventory"]["missing_from_explorer"]
            or report["inventory"]["missing"]
            or report["inventory"]["unclassified"]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
