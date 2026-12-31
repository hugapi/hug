"""Seeded random comparison of the parsers and binders.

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
    """Mostly plausible words, with enough mistakes to reach every rejection."""
    line = []
    for name, kind in fields.items():
        flag = "--" + name.replace("_", "-")
        for _ in range(rng.choice((0, 1, 1, 1, 1, 2)) if kind != "many" else 2):
            if kind in ("bool", "on"):
                line.append([rng.choice((flag, "--no-" + flag[2:]))])
                if rng.random() < 0.05:
                    line[-1][0] += "=" + rng.choice(("true", "", "0"))
                continue
            pool = {
                "int": INTEGERS * 3 + NOT_INTEGERS,
                "choice": ["red", "blue", "red", "Red", "", "green"],
            }.get(kind, WORDS)
            value = rng.choice(pool)
            line.append(
                [f"{flag}={value}"]
                if rng.random() < 0.5 or value.startswith("--")
                else [flag, value]
            )
    rng.shuffle(line)
    if rng.random() < 0.1:
        line.append([rng.choice(("--other", "--other=1", "--no-other", "--Count=1"))])
    return tuple(word for part in line for word in part)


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
    if inputs.keys() - fields.keys() or needed - inputs.keys():
        return Outcome("rejected")
    row = []
    for name, kind in fields.items():
        value = inputs.get(name, UNSET)
        if value is UNSET:
            value = eval(KINDS[kind][1])  # A literal from the table above.
        elif kind == "choice" and value not in ("red", "blue"):
            return Outcome("rejected")
        row.append(value)
    return Outcome("ok", json.dumps(row))


UNSET = object()
REJECTIONS = ("rejected", "unnamed", "returned_errors")


def summary(outcome):
    kind = "rejected" if outcome.kind in REJECTIONS else outcome.kind
    return kind, outcome.detail if kind == "ok" else None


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
                line = argv(rng, fields)
                typed = values(rng, fields)
                for case, group in (
                    (Case("fuzz", "probe", None, None, line), True),
                    (Case("fuzz", "probe", None, typed), False),
                ):
                    seen = {}
                    for adapter in active:
                        if adapter.typed_words is group:
                            outcome, ran = adapter.observe(case)
                            seen[adapter.name] = summary(outcome)
                            count += 1
                            if ran != (outcome.kind == "ok"):
                                problems.append(f"{adapter.name} ran early: {case.id}")
                    if not group and seen:
                        seen["oracle"] = summary(oracle(fields, needed, typed))
                    if len(set(seen.values())) > 1:
                        problems.append(
                            f"seed {seed}/{index}: {case.id}\n    {source.splitlines()[3]}"
                            + "".join(f"\n    {k}: {v}" for k, v in seen.items())
                        )
        finally:
            for adapter in active:
                adapter.close()
    return problems, count
