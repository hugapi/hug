"""Check inputs in Rust and in Python, from JSON and from Python values.

python -I measure_binding.py CORE.so     (needs pydantic as an outside reference)

hug-core   today's binder: JSON, a Rust tree, checks, then Python objects
rust       the same checks made in Rust directly on Python values
pydantic   pydantic-core in strict mode, a mature Rust validator
loop       Python, one check per field in a loop
made       Python, a function generated once for the declaration
"""

import importlib.machinery
import importlib.util
import json
import statistics
import sys
import time
from typing import Annotated

from pydantic import ConfigDict, Field, TypeAdapter, with_config
from typing_extensions import TypedDict

loader = importlib.machinery.ExtensionFileLoader("_core", sys.argv[1])
core = importlib.util.module_from_spec(
    importlib.util.spec_from_file_location("_core", sys.argv[1], loader=loader)
)
loader.exec_module(core)

KINDS = {"int": int, "str": str, "bool": bool, "float": float, "list": list}
SAMPLES = 15


def unique(items):
    found = dict(items)
    if len(found) != len(items):
        raise ValueError("Duplicate field")
    return found


def refuse(name):
    raise ValueError(name)


def loop(fields):
    table = [
        (name, KINDS[kind], json.loads(limits) if limits else None)
        for name, kind, limits in fields
    ]
    names = {name for name, *_ in table}

    def check(values):
        if values.keys() != names:
            refuse("fields")
        for name, kind, limits in table:
            value = values[name]
            if type(value) is not kind:
                refuse(name)
            if kind is int and not -(2**63) <= value < 2**63:
                refuse(name)
            if limits and not limits["ge"] <= value <= limits["le"]:
                refuse(name)
            if kind is list and not all(type(item) is str for item in value):
                refuse(name)

    return check


def made(fields):
    """What dataclasses do: write the checks out once, with no loop."""
    lines = [
        "def check(values):",
        f" if len(values) != {len(fields)}: refuse('fields')",
    ]
    for name, kind, limits in fields:
        lines.append(f" v = values.get({name!r})")
        wrong = [f"type(v) is not {kind}"]
        if limits:
            limit = json.loads(limits)
            wrong.append(f"not {limit['ge']} <= v <= {limit['le']}")
        elif kind == "int":
            wrong.append(f"not {-(2**63)} <= v < {2**63}")
        elif kind == "list":
            wrong.append("v and set(map(type, v)) != {str}")
        lines.append(f" if {' or '.join(wrong)}: refuse({name!r})")
    scope = {"refuse": refuse}
    exec("\n".join(lines), scope)  # noqa: S102 - written above
    return scope["check"]


def reference(fields, rows):
    hints = {}
    for name, kind, limits in fields:
        hint = list[str] if kind == "list" else KINDS[kind]
        hints[name] = Annotated[hint, Field(**json.loads(limits))] if limits else hint
    row = with_config(ConfigDict(strict=True, extra="forbid"))(TypedDict("Row", hints))
    return TypeAdapter(list[row] if rows else row)


def cost(call, budget=0.12):
    start = time.perf_counter()
    call()
    times = max(1, int(budget / SAMPLES / (time.perf_counter() - start + 1e-9)))
    found = []
    for _ in range(SAMPLES):
        start = time.perf_counter()
        for _ in range(times):
            call()
        found.append((time.perf_counter() - start) / times * 1e6)
    return statistics.median(found)


SMALL = [
    ("count", "int", '{"ge": 0, "le": 100}'),
    ("name", "str", ""),
    ("loud", "bool", ""),
]
ROW = [*SMALL, ("weight", "float", "")]
WIDE = [(f"field_{n}", ("int", "str", "bool")[n % 3], "") for n in range(30)]
SAMPLE = {"count": 2, "name": "Ada Lovelace", "loud": True, "weight": 1.5}
CASES = {
    "3 fields": (SMALL, {k: SAMPLE[k] for k in ("count", "name", "loud")}),
    "30 fields": (
        WIDE,
        {n: {"int": 7, "str": "text", "bool": True}[k] for n, k, _ in WIDE},
    ),
    "a list of 120 strings": (
        [("tags", "list", "")],
        {"tags": [f"tag {n}" for n in range(120)]},
    ),
    "1,000 records of 4": (ROW, [dict(SAMPLE, count=n % 100) for n in range(1000)]),
    "100 KB of text": ([("text", "str", "")], {"text": "word and é " * 9000}),
}


def main():
    print(f"microseconds per call, Python {sys.version.split()[0]}")
    for label, (fields, data) in CASES.items():
        rows = isinstance(data, list)
        raw = json.dumps(data).encode()
        rust, model = core.Binder(fields), reference(fields, rows)
        one, two = loop(fields), made(fields)

        def python(check, hook, rows=rows, raw=raw):
            values = json.loads(raw, object_pairs_hook=hook)
            for item in values if rows else (values,):
                check(item)
            return values

        def each(check, rows=rows, data=data):
            for item in data if rows else (data,):
                check(item)

        decode = rust.json_rows if rows else rust.json
        ways = {
            "from JSON": {
                "hug-core": lambda decode=decode, raw=raw: decode(raw),
                "pydantic": lambda model=model, raw=raw: model.validate_json(raw),
                "loop": lambda python=python, one=one: python(one, unique),
                "made": lambda python=python, two=two: python(two, unique),
                "made*": lambda python=python, two=two: python(two, None),
            },
            "from Python": {
                "rust": lambda c=rust.check_rows if rows else rust.check, d=data: c(d),
                "pydantic": lambda model=model, data=data: model.validate_python(data),
                "loop": lambda each=each, one=one: each(one),
                "made": lambda each=each, two=two: each(two),
            },
        }
        for source, calls in ways.items():
            if source == "from JSON":
                assert all(call() == data for call in calls.values()), label
            shown = "".join(
                f"  {name} {cost(call):.2f}" for name, call in calls.items()
            )
            print(f"{label}, {source}:{shown}")
    # Every way has to refuse the same mistakes.
    bad = ({"count": 101}, {"count": True}, {"name": 1}, {"loud": "yes"})
    rust, model = core.Binder(SMALL), reference(SMALL, False)
    for change in bad:
        values = {**CASES["3 fields"][1], **change}
        text = json.dumps(values).encode()
        for call in (
            lambda text=text: rust.json(text),
            lambda values=values: rust.check(values),
            lambda text=text: model.validate_json(text),
            lambda values=values: loop(SMALL)(values),
            lambda values=values: made(SMALL)(values),
        ):
            try:
                call()
            except ValueError:
                continue
            raise AssertionError(change)
    print("made* skips the check for duplicate JSON names, as pydantic does.")


if __name__ == "__main__":
    main()
