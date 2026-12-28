"""Every fresh receiver transformation must have an observable outcome."""

import json
import unittest

from hug import _eligibility
from hug._explorer import Explorer


def cases():
    for module, owner, init in (
        ("builtins", "list", {"new.iterable": "[2,1]"}),
        ("collections", "UserList", {"new.initlist": "[2,1]"}),
        ("collections", "deque", {"new.iterable": "[2,1]"}),
        ("array", "array", {"new.typecode": "B", "new.initializer": "[2,1]"}),
    ):
        for action, values, expected in (
            ("append", ["3"], [2, 1, 3]),
            ("extend", ["[3]"], [2, 1, 3]),
            ("insert", ["1", "3"], [2, 3, 1]),
            ("remove", ["2"], [1]),
            ("sort", [], [1, 2]),
            ("clear", [], []),
            ("reverse", [], [1, 2]),
            ("rotate", ["1"], [1, 2]),
            ("appendleft", ["3"], [3, 2, 1]),
            ("extendleft", ["[3,4]"], [4, 3, 2, 1]),
            ("frombytes", ["A"], [2, 1, 65]),
            ("fromlist", ["[3]"], [2, 1, 3]),
            ("byteswap", [], [2, 1]),
        ):
            if action in _eligibility._CHANGES[module, owner].split():
                yield module, owner + "." + action, init, values, expected
    yield (
        "array",
        "array.fromunicode",
        {"new.typecode": "u", "new.initializer": "ab"},
        ["c"],
        list("abc"),
    )
    for name, args, expected in (
        ("append", ["67"], [65, 66, 67]),
        ("extend", ["[67]"], [65, 66, 67]),
        ("insert", ["1", "67"], [65, 67, 66]),
        ("remove", ["66"], [65]),
        ("reverse", [], [66, 65]),
    ):
        yield "builtins", "bytearray." + name, {"new.ints": "AB"}, args, expected
    source = {"new.kwargs": '{"a":1,"b":2}'}
    yield (
        "builtins",
        "dict.update",
        source | {"kwargs": '{"b":3}'},
        [],
        {"a": 1, "b": 3},
    )
    yield (
        "builtins",
        "dict.setdefault",
        source | {"key": "c", "default": "3"},
        [],
        {"a": 1, "b": 2, "c": 3},
    )
    for action, fields, state in (
        ("pop", {"key": "b"}, {"a": 1}),
        ("popitem", {}, {"b": 2}),
        ("setdefault", {"key": "a", "default": "7"}, {"a": 1, "b": 2}),
        ("update", {"kwargs": '{"b":7}'}, {"a": 1, "b": 7}),
    ):
        inputs = {"new.iterable": '[["a",1],["b",2]]'} | fields
        yield "collections", "UserDict." + action, inputs, [], state
    yield (
        "collections",
        "ChainMap.update",
        {"new.maps": '[{"a":1},{"b":2}]', "kwargs": '{"b":7}'},
        [],
        {"b": 7, "a": 1},
    )
    for name, arg, expected in (
        ("add", "3", [1, 2, 3]),
        ("discard", "1", [2]),
        ("remove", "1", [2]),
        ("difference_update", "[[2]]", [1]),
        ("intersection_update", "[[2]]", [2]),
        ("symmetric_difference_update", "[2,3]", [1, 3]),
        ("update", "[[2,3]]", [1, 2, 3]),
    ):
        yield "builtins", "set." + name, {"new.iterable": "[1,2]"}, [arg], expected
    for name, count in (("update", 3), ("subtract", 1)):
        yield (
            "collections",
            "Counter." + name,
            {"new.iterable": '["a","a"]'},
            ['{"a":1}'],
            {"a": count},
        )
    yield (
        "collections",
        "OrderedDict.move_to_end",
        {"new.other": '{"a":1,"b":2}'},
        ["a"],
        {"b": 2, "a": 1},
    )


class CollectionChanges(unittest.TestCase):
    def test_every_change(self):
        app = Explorer()
        seen = set()
        for module, name, init, args, expected in cases():
            with self.subTest(module=module, name=name):
                forms = app.request({"action": "describe", "module": module})["symbols"]
                form = next(f for f in forms if f["name"] == name)
                self.assertFalse(form["reason"])
                fields = [
                    p["name"]
                    for p in form["parameters"]
                    if not p["name"].startswith("new.")
                ]
                values = init | dict(zip(fields, args))
                reply = app.request(
                    {
                        "action": "run",
                        "module": module,
                        "symbol": name,
                        "values": values,
                    }
                )
                self.assertIn("result", reply, reply)
                self.assertFalse(reply["truncated"])
                result = reply["result"]
                returned = {
                    "dict.setdefault": 3,
                    "UserDict.setdefault": 1,
                    "UserDict.pop": 2,
                    "UserDict.popitem": ["a", 1],
                }
                self.assertEqual(result["return_value"], returned.get(name))
                actual = result["receiver"]
                if name.startswith("set."):
                    actual = sorted(actual)
                self.assertEqual(actual, expected)
                if isinstance(expected, dict):
                    self.assertEqual(list(actual), list(expected))
                seen.add((module, name))
        self.assertEqual(seen, _eligibility._CHANGED_RECEIVERS)

    def test_retry_is_fresh_and_output_stays_bounded(self):
        app = Explorer("builtins.list.append")
        app.catalog()

        def append(items):
            return app.request(
                {
                    "action": "run",
                    "module": "builtins",
                    "symbol": "list.append",
                    "values": {"new.iterable": items, "object": "1"},
                }
            )

        self.assertIn("error", append("3"))
        for _ in range(2):
            self.assertEqual(append("[]")["result"]["receiver"], [1])
        self.assertTrue(append(json.dumps(list(range(50))))["truncated"])
        self.assertTrue(append('[{"password":"secret"}]')["truncated"])
