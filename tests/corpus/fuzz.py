"""Seeded random comparison of the parsers and binders with an oracle.

Each round invents a function, then argv for the command parsers and values for
the JSON and local callers. A failure prints the seed, the function and the
input, which is enough to add a permanent case.
"""

import json
import random

import adapters
from adapters import Outcome
from cases import Case

INTEGERS = ["0", "7", "-3", "+4", "007", str(2**63), str(-(2**80))]
NOT_INTEGERS = ["", " 1", "1 ", "1_0", "٣", "1.0", "x", "0x1", "+-1", "--1"]
WORDS = [
    "a",
    "-",
    "-x",
    "--x",
    "",
    "two words",
    "é",
    "a=b",
    "x,y",
    "0",
    "true",
    "{}",
    "a\\b",
    "'",
]
KINDS = {
    "int": ("int", "5"),
    "str": ("str", "'base'"),
    "bool": ("bool", "False"),
    "on": ("bool", "True"),
    "choice": ("Literal['red', 'blue']", "'red'"),
    "many": ("list[str]", None),
}
WRONG = object()
NAMES = ("count", "name", "deep_dive", "color", "items", "limit")


def declare(rng):
    """Return source for a random keyword-only function and its field kinds."""
    fields = {
        name: rng.choice(list(KINDS))
        for name in rng.sample(NAMES, rng.randint(1, len(NAMES)))
    }
    params, needed = [], set()
    for name, kind in fields.items():
        annotation, default = KINDS[kind]
        # A required switch is spelled differently on purpose. See the notes.
        if default is None or kind not in ("bool", "on") and rng.random() < 0.4:
            needed.add(name)
            params.append(f"{name}: {annotation}")
        else:
            params.append(f"{name}: {annotation} = {default}")
    source = (
        "import json\nfrom typing import Literal\nCALLS = []\n"
        f"def probe(*, {', '.join(params)}) -> str:\n"
        "    CALLS.append('probe')\n"
        f"    return json.dumps([{', '.join(fields)}])\n"
    )
    return source, fields, needed


def argv(rng, fields):
    """Mostly plausible words, with enough mistakes to reach every rejection.

    Return what each part was meant to be as well, so the oracle never parses.
    """
    parts = []
    for name, kind in fields.items():
        flag = "--" + name.replace("_", "-")
        for _ in range(rng.choice((0, 1, 1, 1, 1, 2)) if kind != "many" else 2):
            if kind in ("bool", "on"):
                on = rng.random() < 0.5
                word = flag if on else "--no-" + flag[2:]
                if rng.random() < 0.05:
                    word += "=" + rng.choice(("true", "", "0"))
                    on = WRONG
                parts.append((name, on, [word]))
                continue
            pool = {
                "int": INTEGERS * 3 + NOT_INTEGERS,
                "choice": ["red", "blue", "red", "Red", "", "green"],
            }.get(kind, WORDS)
            value = rng.choice(pool)
            meant = value
            if kind == "int":
                meant = WRONG if value in NOT_INTEGERS else int(value)
            if rng.random() < 0.5 or value.startswith("--"):
                parts.append((name, meant, [f"{flag}={value}"]))
            else:
                # Alone, this word is an option and not a value.
                meant = WRONG if value == "-x" else meant
                parts.append((name, meant, [flag, value]))
    rng.shuffle(parts)
    if rng.random() < 0.1:
        word = rng.choice(("--other", "--other=1", "--no-other", "--Count=1"))
        parts.append(("other", WRONG, [word]))
    return tuple(word for *_, words in parts for word in words), parts


def meaning(fields, parts):
    """The inputs those parts spell, with WRONG for each that cannot be read."""
    inputs = {}
    for name, value, _ in parts:
        if fields.get(name) == "many":
            inputs.setdefault(name, [])
            if value is WRONG or inputs[name] is WRONG:
                inputs[name] = WRONG
            else:
                inputs[name].append(value)
        else:
            inputs[name] = WRONG if name in inputs else value
    return inputs


def values(rng, fields):
    """Well-typed Python values plus wrong choices, missing and unknown names."""
    result = {}
    for name, kind in fields.items():
        if rng.random() < 0.15:
            continue
        result[name] = {
            "int": lambda: rng.choice((0, 7, -3, 2**63 - 1, -(2**63))),
            "str": lambda: rng.choice(WORDS),
            "bool": lambda: rng.random() < 0.5,
            "on": lambda: rng.random() < 0.5,
            "choice": lambda: rng.choice(("red", "blue", "blue", "Red")),
            "many": lambda: rng.sample(WORDS, rng.randint(0, 3)),
        }[kind]()
    if rng.random() < 0.05:
        result["other"] = 1
    return result


def oracle(fields, needed, inputs):
    """What valid means, computed here without any Hug code."""
    wrong = (inputs.keys() - fields.keys()) | (needed - inputs.keys())
    row = []
    for name, kind in fields.items():
        # The defaults are literals from the table above.
        value = inputs[name] if name in inputs else eval(KINDS[kind][1] or "None")
        if value is WRONG or kind == "choice" and value not in ("red", "blue"):
            wrong.add(name)
        row.append(value)
    if wrong:
        return Outcome("rejected", frozenset(wrong))
    return Outcome("ok", json.dumps(row))


REJECTIONS = ("rejected", "unnamed", "returned_errors")


def agrees(outcome, expected):
    """A rejection may name any one of the wrong fields, and no other."""
    if expected.kind == "ok":
        return outcome.kind == "ok" and outcome.detail == expected.detail
    return outcome.kind in REJECTIONS and (
        outcome.detail is None or outcome.detail.replace("-", "_") in expected.detail
    )


def compare(names, *, seed, rounds, each):
    """Return disagreements and the number of calls made."""
    problems, count = [], 0
    chosen = [adapters.ADAPTERS[name] for name in names]
    for index in range(rounds):
        rng = random.Random(f"{seed}/{index}")
        source, fields, needed = declare(rng)
        active = []
        for kind in chosen:
            adapter = kind(adapters.implementation(kind))
            adapter.modules["fuzz"] = adapters.build(source, "corpus_fuzz")
            active.append(adapter)
        try:
            for _ in range(each):
                line, parts = argv(rng, fields)
                typed = values(rng, fields)
                for case, group, inputs in (
                    (
                        Case("fuzz", "probe", None, None, line),
                        True,
                        meaning(fields, parts),
                    ),
                    (Case("fuzz", "probe", None, typed), False, typed),
                ):
                    expected = oracle(fields, needed, inputs)
                    for adapter in active:
                        if adapter.typed_words is not group:
                            continue
                        outcome, ran = adapter.observe(case)
                        count += 1
                        if ran != (outcome.kind == "ok"):
                            problems.append(f"{adapter.name} ran early: {case.id}")
                        if not agrees(outcome, expected):
                            problems.append(
                                f"seed {seed}/{index}: {case.id}\n"
                                f"    {source.splitlines()[3]}\n"
                                f"    {adapter.name}: {outcome}\n"
                                f"    expected: {expected}"
                            )
        finally:
            for adapter in active:
                adapter.close()
    return problems, count
