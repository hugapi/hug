"""Reviewed local standard-library chains. Run with installed Hug and --replay.

Each row passes the first method's result to a second method. Only the listed
in-memory operations are approved, once per step. These are private Workspace
checks, independent of catalog eligibility, terminal and graphical coverage.
"""

import argparse
import ast
import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from hug._workspace import Workspace


class Journey(NamedTuple):
    target: str
    inputs: tuple
    method: str
    arguments: tuple
    finish: str
    remaining: tuple
    expected: str | int | bool | tuple


# Literal oracles, independent of both Python export and the live preview.
# Nested tuples in inputs travel as JSON arrays.
JOURNEYS = (
    Journey(
        "fractions.Fraction",
        (22, 7),
        "limit_denominator",
        (5,),
        "as_integer_ratio",
        (),
        (16, 5),
    ),
    Journey("decimal.Decimal", ("12.50",), "scaleb", (2,), "to_eng_string", (), "1250"),
    Journey(
        "statistics.NormalDist", (10, 2), "cdf", (10,), "as_integer_ratio", (), (1, 2)
    ),
    Journey("datetime.date", (2024, 2, 29), "ctime", (), "startswith", ("Thu",), True),
    Journey(
        "datetime.datetime", (2024, 12, 31, 23, 59), "date", (), "isoweekday", (), 2
    ),
    Journey(
        "datetime.time", (14, 3, 30), "isoformat", (), "removesuffix", (":30",), "14:03"
    ),
    Journey(
        "datetime.timedelta", (1, 3600), "total_seconds", (), "is_integer", (), True
    ),
    Journey(
        "pathlib.PurePosixPath",
        ("/menu/fruit.csv",),
        "relative_to",
        ("/menu",),
        "match",
        ("*.csv",),
        True,
    ),
    Journey(
        "collections.Counter",
        (("plum", "pear", "plum"),),
        "most_common",
        (2,),
        "pop",
        (),
        ("pear", 1),
    ),
    Journey(
        "collections.deque",
        (("  next  ", "later"),),
        "popleft",
        (),
        "strip",
        (),
        "next",
    ),
    Journey(
        "collections.OrderedDict",
        ((("green", 2), ("blue", 3)),),
        "copy",
        (),
        "popitem",
        (False,),
        ("green", 2),
    ),
    Journey("json.loads", ('{"items":[4,7,4]}',), "get", ("items",), "count", (4,), 2),
    Journey(
        "tomllib.loads",
        ('[shop]\nname="fig"',),
        "get",
        ("shop",),
        "get",
        ("name",),
        "fig",
    ),
    Journey(
        "urllib.parse.parse_qs",
        ("tag=fig&tag=apple&tag=pear",),
        "get",
        ("tag",),
        "index",
        ("apple",),
        1,
    ),
    Journey(
        "email.message_from_string",
        ("Subject: Re: receipt\n\nOK",),
        "get",
        ("Subject",),
        "removeprefix",
        ("Re: ",),
        "receipt",
    ),
    Journey(
        "html.unescape",
        ("&lt;b&gt;Pear&lt;/b&gt;",),
        "removeprefix",
        ("<b>",),
        "removesuffix",
        ("</b>",),
        "Pear",
    ),
    Journey(
        "textwrap.TextWrapper", (7,), "wrap", ("one two three",), "pop", (0,), "one two"
    ),
    Journey(
        "string.Template",
        ("$fruit pie costs $amount",),
        "get_identifiers",
        (),
        "index",
        ("amount",),
        1,
    ),
    Journey(
        "unicodedata.normalize",
        ("NFC", "Cafe\u0301"),
        "encode",
        ("utf-8",),
        "hex",
        (),
        "436166c3a9",
    ),
    Journey(
        "base64.b64decode", ("dGVzdA==",), "decode", ("ascii",), "upper", (), "TEST"
    ),
    Journey(
        "binascii.unhexlify",
        ("41422d4344",),
        "decode",
        ("ascii",),
        "partition",
        ("-",),
        ("AB", "-", "CD"),
    ),
    Journey("codecs.encode", ("Gur dhvpx", "rot_13"), "split", (), "pop", (), "quick"),
    Journey("shlex.split", ('ship "two boxes" soon',), "pop", (1,), "count", (" ",), 1),
    Journey(
        "builtins.frozenset",
        (("apple", "pear"),),
        "difference",
        (("pear",),),
        "isdisjoint",
        (("apple",),),
        False,
    ),
    Journey(
        "calendar.Calendar",
        (0,),
        "monthdayscalendar",
        (2024, 2),
        "index",
        ((26, 27, 28, 29, 0, 0, 0),),
        4,
    ),
    Journey(
        "difflib.SequenceMatcher",
        (None, "apple", "apply"),
        "get_opcodes",
        (),
        "pop",
        (),
        ("replace", 4, 5, 4, 5),
    ),
    Journey(
        "io.StringIO", ("red,blue\ngreen",), "readline", (), "rstrip", (), "red,blue"
    ),
)


def exercise(case, workspace, record):
    module, name = case.target.rsplit(".", 1)
    operation = {"op": "call", "module": module, "name": name}
    expected_source = [f"import {module}"]
    for label, target, inputs, member in (
        ("original", case.target, case.inputs, case.method),
        ("intermediate", f"original.{case.method}", case.arguments, case.finish),
        ("answer", f"intermediate.{case.finish}", case.remaining, None),
    ):
        args = json.loads(json.dumps(inputs))
        operation.update(args=args, label=label)
        denied = workspace.request(operation)
        if denied["ok"] or "approve" not in denied["error"]:
            raise ValueError(f"Expected approval refusal for {target}: {denied}")
        reply = workspace.request(dict(operation, approval="once"))
        if not reply["ok"]:
            raise ValueError(f"{target}: {reply['error']}")
        result = reply["result"]
        preview = result["preview"]
        record["steps"].append(
            {
                "operation": target,
                "type": result["type"],
                "kind": preview["kind"],
                "text": preview["text"],
            }
        )
        if member and member not in result["members"]:
            raise ValueError(f"{member} missing on {result['type']}")
        operation = {"op": "invoke", "token": result["token"], "name": member}
        expected_source.append(f"{label} = {target}({', '.join(map(repr, args))})")
    if isinstance(case.expected, tuple):
        expected_rows = [[str(i), str(item)] for i, item in enumerate(case.expected)]
        record["steps"][-1]["rows"] = preview.get("rows")
        matches = preview.get("rows") == expected_rows
    else:
        matches = preview["text"] == str(case.expected)
    if result["type"] != type(case.expected).__name__ or not matches:
        raise ValueError(f"Wrong final result for {case.expected!r}")
    reply = workspace.request({"op": "source"})
    if not reply["ok"]:
        raise ValueError(reply["error"])
    source = reply["source"]
    if ast.dump(ast.parse(source)) != ast.dump(ast.parse("\n".join(expected_source))):
        raise ValueError("Unexpected export. Review before replay.")
    record["source"] = source
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay", action="store_true", required=True)
    args = parser.parse_args()
    if len({case.target for case in JOURNEYS}) != len(JOURNEYS):
        parser.error("Count each starting callable only once.")
    rows = []
    with args.output.open("x") as output:
        for case in JOURNEYS:
            record = {
                "target": case.target,
                "expected": case.expected,
                "steps": [],
                "passed": False,
            }
            rows.append(record)
            try:
                with closing(Workspace()) as workspace:
                    source = exercise(case, workspace, record)
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-c",
                        source
                        + f"\nassert type(answer) is {type(case.expected).__name__} and answer == {case.expected!r}",
                    ],
                    check=True,
                    timeout=15,
                )
                record["passed"] = True
            except (ValueError, subprocess.SubprocessError) as exc:
                record["error"] = str(exc)
                print(case.target, exc)
        json.dump(rows, output, indent=2)
    passed = sum(row["passed"] for row in rows)
    print(f"{passed}/{len(rows)} private Workspace journeys and fresh replays")
    return int(passed != len(rows))


if __name__ == "__main__":
    sys.exit(main())
