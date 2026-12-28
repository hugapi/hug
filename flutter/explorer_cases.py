"""Reviewed inputs and expected displays shared by the two installed clients."""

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
