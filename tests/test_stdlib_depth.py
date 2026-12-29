"""Reviewed in-memory forms, exercised through the isolated explorer."""

import unittest

from hug._eligibility import permitted
from hug._explorer import Explorer


class StdlibDepth(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def invoke(self, module, name, **values):
        if not self.app.current or self.app.current[0] != module:
            self.app.request({"action": "describe", "module": module})
        return self.app.request(
            {"action": "run", "module": module, "symbol": name, "values": values}
        )

    def test_translate_from_byte_table(self):
        reply = self.invoke("builtins", "bytes.maketrans", frm="ab", to="BA")
        table = reply["bytes"]["hex"]
        self.assertEqual(table, bytes.maketrans(b"ab", b"BA").hex())
        for name, field in (
            ("bytes.translate", "new.o"),
            ("bytearray.translate", "new.ints"),
        ):
            values = {field: "abc!", "delete": "!"}
            translated = self.invoke("builtins", name, table=table, **values)
            self.assertEqual(translated["bytes"]["utf8"], "BAc")
            deleted = self.invoke("builtins", name, table="null", **values)
            self.assertEqual(deleted["bytes"]["utf8"], "abc")
            for bad in ("zz", "ab", "00" * 257):
                error = self.invoke("builtins", name, table=bad, **values)
                self.assertIn("table", error["error"])

    def test_calendar_fields_and_rfc_date(self):
        day = {"new.year": "2024", "new.month": "2", "new.day": "29"}
        clock = {
            "new.hour": "12",
            "new.minute": "30",
            "new.second": "1",
            "new.microsecond": "400",
            "new.fold": "1",
            "new.tzinfo": "+05:30",
        }
        for cls, args in (("date", day), ("time", clock), ("datetime", day | clock)):
            for field, value in args.items():
                name = cls + "." + field[4:]
                with self.subTest(name):
                    reply = self.invoke("datetime", name, **args)
                    expected = "UTC+05:30" if field == "new.tzinfo" else int(value)
                    self.assertEqual(reply.get("result"), expected, reply)
        invalid = self.invoke("datetime", "date.day", **{**day, "new.year": "2023"})
        self.assertIn("day", invalid["error"])
        reply = self.invoke(
            "email.utils", "format_datetime", dt="2024-02-29T12:30+05:30"
        )
        self.assertEqual(reply["result"], "Thu, 29 Feb 2024 12:30:00 +0530")
        self.assertIn(
            "dt", self.invoke("email.utils", "format_datetime", dt="today")["error"]
        )
        self.assertFalse(permitted("email.utils", "formatdate"))
        self.assertFalse(permitted("datetime", "datetime.now"))

    def test_buffer_collection_and_distribution_properties(self):
        for module, name, args, expected in [
            ("builtins", "memoryview.ndim", {"new.obj": "é"}, 1),
            ("builtins", "memoryview.obj", {"new.obj": "é"}, repr("é".encode())),
            ("builtins", "memoryview.readonly", {"new.obj": "é"}, True),
            (
                "collections",
                "deque.maxlen",
                {"new.iterable": "[1,2,3]", "new.maxlen": "2"},
                2,
            ),
            (
                "collections",
                "ChainMap.parents",
                {"new.maps": '[{"a":1},{"a":2}]'},
                "ChainMap({'a': 2})",
            ),
            *[
                (
                    "statistics",
                    "NormalDist." + key,
                    {"new.mu": "3", "new.sigma": "2"},
                    2.0 if key == "stdev" else 3.0,
                )
                for key in ("mean", "median", "mode", "stdev")
            ],
        ]:
            with self.subTest(name):
                reply = self.invoke(module, name, **args)
                self.assertEqual(reply.get("result"), expected, reply)
        self.assertFalse(permitted("builtins", "memoryview.release"))
        self.assertFalse(permitted("collections", "ChainMap.clear"))

    def test_mixin_shadows_the_generic_base(self):
        import ast

        from hug import _stdlib

        tree = ast.parse("""
class _Mixin:
    overlaps = None
class _Base:
    def overlaps(self, other): ...
    def hosts(self): ...
    def subnets(self): ...
class Example(_Mixin, _Base[int]): ...
class Ambiguous(External, _Base[int]): ...
""")
        found = _stdlib._declarations(tree.body, "typeshed")[0]
        _stdlib._inherited_methods(tree, found, "typeshed", {"Example.hosts": {}})
        self.assertEqual(found["Example.subnets"]["method_owner"], "_Base")
        self.assertNotIn("Example.overlaps", found)
        self.assertNotIn("Example.hosts", found)
        self.assertNotIn("Ambiguous.subnets", found)
        self.assertFalse(permitted("ipaddress", "Example.subnets"))

    def test_inherited_network_operations(self):
        for cls, network, first, last, child, sibling in (
            (
                "IPv4Network",
                "192.0.2.0/30",
                "192.0.2.1",
                "192.0.2.3",
                "192.0.2.0/31",
                "192.0.2.2/31",
            ),
            (
                "IPv6Network",
                "2001:db8::/126",
                "2001:db8::1",
                "2001:db8::3",
                "2001:db8::/127",
                "2001:db8::2/127",
            ),
        ):
            for method, args, expected in [
                ("address_exclude", {"other": child}, [sibling]),
                ("compare_networks", {"other": child}, -1),
                ("overlaps", {"other": sibling}, True),
                ("supernet_of", {"other": child}, True),
                ("subnet_of", {"other": child}, False),
                ("subnets", {}, [child, sibling]),
                ("num_addresses", {}, 4),
                ("broadcast_address", {}, last),
                ("with_prefixlen", {}, network),
            ]:
                with self.subTest(cls=cls, method=method):
                    reply = self.invoke(
                        "ipaddress",
                        cls + "." + method,
                        **{"new.address": network, **args},
                    )
                    self.assertEqual(reply.get("result"), expected, reply)
            hosts = self.invoke("ipaddress", cls + ".hosts", **{"new.address": network})
            self.assertEqual(hosts["result"][0], first)
            self.assertEqual(last in hosts["result"], cls == "IPv6Network")
            for invalid in ("localhost", "::1%link", "192.0.2.1/24"):
                reply = self.invoke(
                    "ipaddress",
                    cls + ".overlaps",
                    **{"new.address": network, "other": invalid},
                )
                self.assertIn("other", reply["error"])
        large = self.invoke("ipaddress", "IPv6Network.hosts", **{"new.address": "::/0"})
        self.assertTrue(large["truncated"])
        self.assertEqual(len(large["result"]), 50)

    def test_mutable_protocols_use_real_receivers(self):
        for module, name, values, result in [
            (
                "builtins",
                "list.reverse",
                {"new.iterable": '[1,"two",3]'},
                [3, "two", 1],
            ),
            ("builtins", "bytearray.reverse", {"new.ints": "AB"}, [66, 65]),
            (
                "collections",
                "deque.reverse",
                {"new.iterable": "[1,2,3]", "new.maxlen": "2"},
                [3, 2],
            ),
            (
                "array",
                "array.reverse",
                {"new.typecode": "h", "new.initializer": "[1,-2]"},
                [-2, 1],
            ),
            (
                "builtins",
                "dict.update",
                {"new.kwargs": '{"a":1,"b":2}', "kwargs": '{"b":3}'},
                {"a": 1, "b": 3},
            ),
        ]:
            with self.subTest(name):
                reply = self.invoke(module, name, **values)
                self.assertEqual(
                    reply.get("result"),
                    {"return_value": None, "receiver": result},
                    reply,
                )
        source = {"new.kwargs": '{"a":1,"b":2}'}
        inserted = self.invoke(
            "builtins", "dict.setdefault", key="c", default="3", **source
        )
        self.assertEqual(
            inserted["result"],
            {"return_value": 3, "receiver": {"a": 1, "b": 2, "c": 3}},
        )
        self.assertEqual(
            self.invoke("builtins", "dict.popitem", **source)["result"], ["b", 2]
        )
        self.assertEqual(
            self.invoke("builtins", "set.pop", **{"new.iterable": "[7,7]"})["result"], 7
        )
        self.assertIn(
            "error", self.invoke("builtins", "set.pop", **{"new.iterable": "[]"})
        )
        self.assertFalse(permitted("builtins", "dict.clear"))
        self.assertFalse(permitted("typing", "MutableMapping.update"))
        self.assertFalse(permitted("array", "array.fromfile"))

    def test_mapping_overload_and_failed_update(self):
        catalog = self.app.request({"action": "describe", "module": "builtins"})
        form = next(s for s in catalog["symbols"] if s["name"] == "dict.update")
        self.assertEqual(form["declaration_module"], "typing")
        index = next(
            i
            for i, v in enumerate(form["variants"])
            if "Iterable" in v["signature"] and "**kwargs" not in v["signature"]
        )
        request = {
            "action": "run",
            "module": "builtins",
            "symbol": "dict.update",
            "variant": index,
        }
        invalid = self.app.request(dict(request, values={"m": "[[1,2,3]]"}))
        self.assertIn("error", invalid)
        valid = self.app.request(dict(request, values={"m": '[["x",2],["y",3]]'}))
        self.assertEqual(valid["result"]["receiver"], {"x": 2, "y": 3})

    def test_fixed_function_inputs(self):
        for module, name, variant, values, expected in [
            (
                "builtins",
                "map",
                0,
                {"func": "str.strip", "iterable": '[" tea ", " cocoa"]'},
                ["tea", "cocoa"],
            ),
            (
                "builtins",
                "map",
                1,
                {"func": "add", "iterable": "[1,2]", "iter2": "[3,4]"},
                [4, 6],
            ),
            (
                "builtins",
                "filter",
                0,
                {"function": "None", "iterable": "[0,1,null,2]"},
                [1, 2],
            ),
            (
                "builtins",
                "filter",
                3,
                {"function": "str.isalpha", "iterable": '["a","1","ß"]'},
                ["a", "ß"],
            ),
            (
                "builtins",
                "sorted",
                1,
                {"key": "str.casefold", "iterable": '["tea","Z","Ana"]'},
                ["Ana", "tea", "Z"],
            ),
            (
                "collections",
                "UserList.sort",
                1,
                {"new.initlist": '["Tea","apple","pear"]', "key": "str.casefold"},
                {"receiver": ["apple", "pear", "Tea"], "return_value": None},
            ),
            ("functools", "reduce", 1, {"function": "add", "iterable": "[1,2,3]"}, 6),
            (
                "itertools",
                "accumulate",
                1,
                {"func": "max", "iterable": "[4,1,5]"},
                [4, 4, 5],
            ),
            (
                "itertools",
                "groupby",
                1,
                {"key": "str.casefold", "iterable": '["A","a","B"]'},
                [["a", ["A", "a"]], ["b", ["B"]]],
            ),
            (
                "itertools",
                "dropwhile",
                None,
                {"predicate": "str.isspace", "iterable": '[" ","a"," ","b"]'},
                ["a", " ", "b"],
            ),
            (
                "itertools",
                "filterfalse",
                None,
                {"function": "str.isdecimal", "iterable": '["1","abc","3"]'},
                ["abc"],
            ),
        ]:
            with self.subTest(name=name, variant=variant):
                if not self.app.current or self.app.current[0] != module:
                    self.app.request({"action": "describe", "module": module})
                request = {
                    "action": "run",
                    "module": module,
                    "symbol": name,
                    "values": values,
                }
                if variant is not None:
                    request["variant"] = variant
                reply = self.app.request(request)
                self.assertEqual(reply.get("result"), expected, reply)

    def test_choices_do_not_resolve_names_or_grant_other_signatures(self):
        from hug._explorer import _form
        from hug._stdlib_inputs import convert_input

        for name in ("open", "str.format", "lambda x: x", "operator.attrgetter"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "listed"):
                convert_input("builtins", "map", "func", name)
            reply = self.invoke("builtins", "map", func=name, iterable="[]")
            self.assertIn("listed", reply["error"])
        self.assertIn(
            "listed", self.invoke("builtins", "map", func="add", iterable="[]")["error"]
        )
        self.assertIn(
            "error", self.invoke("builtins", "map", func="len", iterable="[1]")
        )
        self.assertEqual(
            self.invoke("builtins", "map", func="len", iterable='["ok"]')["result"], [2]
        )
        forms = self.app.current[1]
        self.assertTrue(forms["map"]["variants"][2]["reason"])
        self.assertTrue(forms["filter"]["variants"][1]["reason"])
        original = next(s for s in self.app.current[2]["symbols"] if s["name"] == "map")
        self.assertTrue(_form("builtins", original, {})["reason"])
        self.assertTrue(
            _form("builtins", original, {"map": original}, external=True)["reason"]
        )
        override = dict(original, source="override")
        self.assertTrue(_form("builtins", override, {"map": override})["reason"])
        self.assertFalse(permitted("operator", "call"))
        self.assertFalse(permitted("operator", "methodcaller"))

    def test_fixed_iterators_validate_all_rows_and_bound_the_preview(self):
        import json

        def pairs(rows, function="subtract"):
            return self.invoke(
                "itertools", "starmap", function=function, iterable=json.dumps(rows)
            )

        self.assertEqual(pairs([[7, 3], [4, 6]])["result"], [4, -2])
        form = self.app.current[1]["starmap"]
        self.assertIn("[[2, 3]", form["doc"])
        self.assertEqual(form["parameters"][1]["control"], "json")
        self.assertIn("listed", pairs([], "open")["error"])
        self.assertIn("listed", pairs([], "str.strip")["error"])
        self.assertIn("pairs", pairs({})["error"])
        rows = [[1, 2]] * 60
        for invalid in ("ab", [1], [1, 2, 3], {"x": 1, "y": 2}):
            self.assertIn("row 61", pairs(rows + [invalid])["error"])
        reply = pairs(rows)
        self.assertEqual(reply["result"], [-1] * 50)
        self.assertTrue(reply["iterator_preview"])
        self.assertTrue(reply["truncated"])

        def prefix(predicate):
            return self.invoke(
                "itertools",
                "takewhile",
                predicate=predicate,
                iterable='["a","ß","1","b"]',
            )

        self.assertIn("listed", prefix("str.format")["error"])
        self.assertEqual(prefix("str.isalpha")["result"], ["a", "ß"])

    def test_byte_diff_converts_lines_without_decoding_or_opening_labels(self):
        import difflib

        def compare(method, lines='["ff0a"]'):
            return self.invoke(
                "difflib",
                "diff_bytes",
                dfunc=method,
                a='["410a"]',
                b=lines,
                fromfile="été",
                tofile="new",
            )

        for function in (difflib.unified_diff, difflib.context_diff):
            expected = difflib.diff_bytes(
                function, [b"A\n"], [b"\xff\n"], "été".encode(), b"new"
            )
            self.assertEqual(
                compare(function.__name__)["result"], list(map(repr, expected))
            )
        self.assertIn("listed", compare("difflib.ndiff")["error"])
        for lines in ('["41", 2]', '["41", "fg"]', '["41", "' + "00" * 1025 + '"]'):
            self.assertIn("b — line 2", compare("unified_diff", lines)["error"])

    def test_mapping_mixins_show_the_fresh_receiver_and_shared_owner(self):
        source = {"new.iterable": '[["a",1],["b",2]]'}
        for method, values, result, state in (
            ("pop", {"key": "a"}, 1, {"b": 2}),
            ("popitem", {}, ["a", 1], {"b": 2}),
            ("setdefault", {"key": "c", "default": "3"}, 3, {"a": 1, "b": 2, "c": 3}),
            ("update", {"m": '[["b",3]]'}, None, {"a": 1, "b": 3}),
        ):
            reply = self.invoke("collections", f"UserDict.{method}", **source, **values)
            self.assertEqual(
                reply["result"], {"return_value": result, "receiver": state}
            )
        self.assertIn(
            "error", self.invoke("collections", "UserDict.pop", key="x", **source)
        )
        reply = self.invoke(
            "collections",
            "ChainMap.update",
            **{"new.maps": '[{"a":1},{"a":0,"b":2}]', "m": '[["b",3],["c",4]]'},
        )
        self.assertEqual(
            reply["result"],
            {"return_value": None, "receiver": {"a": 1, "b": 3, "c": 4}},
        )
        forms = self.app.current[1]
        for name in ("ChainMap.update", "UserDict.update"):
            self.assertEqual(forms[name]["method_owner"], "MutableMapping")
            self.assertEqual(forms[name]["declaration_module"], "typing")
            self.assertIn("Iterable[tuple[", forms[name]["signature"])
            self.assertTrue(
                any(
                    v["signature"].startswith("(**kwargs")
                    for v in forms[name]["variants"]
                )
            )
            field = next(p for p in forms[name]["parameters"] if p["name"] == "m")
            self.assertEqual(field["control"], "json")
            self.assertTrue(field["required"])
        self.assertNotIn("method_owner", forms["ChainMap.pop"])
        self.assertFalse(permitted("collections", "UserDict.clear"))

    def test_function_mutations_preview_a_fresh_input(self):
        for module, name, values, expected in (
            ("heapq", "heapify", {"x": "[5,2,1]"}, {"x": [1, 2, 5]}),
            (
                "heapq",
                "heappush",
                {"heap": "[1,2,5]", "item": "0"},
                {"heap": [0, 1, 5, 2]},
            ),
            (
                "operator",
                "setitem",
                {"a": '{"x":1}', "b": "y", "c": "[2,3]"},
                {"a": {"x": 1, "y": [2, 3]}},
            ),
            ("operator", "delitem", {"a": "[10,12,14]", "b": "1"}, {"a": [10, 14]}),
            (
                "bisect",
                "insort_left",
                {"a": "[1,2,4]", "x": "-2", "key": "abs"},
                {"a": [1, -2, 2, 4]},
            ),
            (
                "bisect",
                "insort_right",
                {"a": "[1,2,4]", "x": "-2", "key": "abs"},
                {"a": [1, 2, -2, 4]},
            ),
        ):
            with self.subTest(name=name):
                reply = self.invoke(module, name, **values)
                self.assertEqual(
                    reply.get("result"), {"return_value": None, **expected}, reply
                )
                form = self.app.current[1][name]
                self.assertEqual(form["parameters"][0]["control"], "json")
                self.assertIn("No changes are saved", form["doc"])
        self.assertIn(
            "listed",
            self.invoke("bisect", "insort_left", a="[]", x="1", key="eval")["error"],
        )
        self.assertIn("array", self.invoke("heapq", "heapify", x="{}")["error"])
        self.assertIn("error", self.invoke("heapq", "heappush", heap="[1]", item="x"))
        self.assertEqual(self.invoke("heapq", "heappop", heap="[1,2]")["result"], 1)
        self.assertIn("error", self.invoke("operator", "delitem", a="[]", b="1"))
        self.assertIn(
            "array or object",
            self.invoke("operator", "setitem", a="1", b="1", c="2")["error"],
        )
        self.assertFalse(permitted("operator", "attrgetter"))
        self.assertFalse(permitted("_heapq", "heapify"))

    def test_public_max_heap_only_when_declared(self):
        import sys

        self.app.request({"action": "describe", "module": "heapq"})
        forms = self.app.current[1]
        if sys.version_info < (3, 14):
            self.assertNotIn("heapify_max", forms)
            return
        for name, values, result, state in (
            ("heapify_max", {"x": "[1,2,4]"}, None, [4, 2, 1]),
            ("heappush_max", {"heap": "[4,2,1]", "item": "3"}, None, [4, 3, 1, 2]),
            ("heappop_max", {"heap": "[4,2,1]"}, 4, [2, 1]),
            ("heappushpop_max", {"heap": "[4,2,1]", "item": "5"}, 5, [4, 2, 1]),
            ("heapreplace_max", {"heap": "[4,2,1]", "item": "5"}, 4, [5, 2, 1]),
        ):
            reply = self.invoke("heapq", name, **values)
            self.assertEqual(
                reply["result"], {"return_value": result, next(iter(values)): state}
            )

    def test_url_tuple_specializations_assemble_without_network_operations(self):
        split = {
            "scheme": "https",
            "netloc": "example.org",
            "path": "/a",
            "query": "",
            "fragment": "b",
        }
        for name, parts, url in (
            (
                "DefragResult",
                {"url": "https://example.org/a", "fragment": "b"},
                "https://example.org/a#b",
            ),
            ("SplitResult", split, "https://example.org/a#b"),
            ("ParseResult", {**split, "params": "v1"}, "https://example.org/a;v1#b"),
        ):
            for suffix, control in (("", "text"), ("Bytes", "utf8")):
                cls = name + suffix
                result = self.invoke("urllib.parse", cls, **parts)
                form = self.app.current[1][cls]
                self.assertEqual(form["constructor"], f"_{name}Base")
                self.assertEqual({f["control"] for f in form["parameters"]}, {control})
                fields = [parts[f["name"]] for f in form["parameters"]]
                self.assertEqual(
                    result["result"],
                    [repr(v.encode()) if suffix else v for v in fields],
                )
                reply = self.invoke(
                    "urllib.parse",
                    cls + ".geturl",
                    **{"new." + k: v for k, v in parts.items()},
                )
                self.assertEqual(reply["result"], repr(url.encode()) if suffix else url)
        self.assertFalse(permitted("urllib.parse", "SplitResult.password"))
        self.assertFalse(permitted("urllib.request", "urlopen"))

    def test_url_tuple_does_not_guess_overrides_or_other_mixins(self):
        import ast

        from hug import _stdlib

        text = """
class _DefragResultBase(NamedTuple, Generic[AnyStr]):
    url: AnyStr
    fragment: AnyStr

class DefragResult(_DefragResultBase[str], _ResultMixinStr):
    def geturl(self) -> str: ...
"""
        for source, origin in (
            (text, "override"),
            (text.replace("_ResultMixinStr", "Other"), "typeshed"),
            (text.replace("fragment: AnyStr", "fragment: AnyStr = ..."), "typeshed"),
            (text.replace("[str]", "[bytes]"), "typeshed"),
        ):
            tree = ast.parse(source)
            found, _ = _stdlib._declarations(tree.body, origin)
            _stdlib._constructors({"name": "urllib.parse"}, tree, found, origin)
            self.assertFalse(found["DefragResult"]["signature"])

    def test_callable_factories_explain_alternatives_without_permission(self):
        for module, name, hint in (
            ("operator", "attrgetter", "operator.getitem"),
            ("operator", "itemgetter", "operator.getitem"),
            ("operator", "methodcaller", "reviewed method"),
            ("operator", "call", "target function"),
            ("functools", "partial", "original function"),
            ("collections", "Counter.fromkeys", "dict.fromkeys"),
            ("collections", "ChainMap.clear", "ChainMap.parents"),
        ):
            with self.subTest(name=name):
                reply = self.invoke(module, name)
                form = self.app.current[1][name]
                self.assertFalse(permitted(module, name))
                self.assertIn(hint, form["doc"])
                self.assertEqual(reply["error"], form["reason"])
        self.assertEqual(
            self.invoke("operator", "getitem", a='{"fruit":"pear"}', b="fruit")[
                "result"
            ],
            "pear",
        )
