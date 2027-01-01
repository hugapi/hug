"""Run one corpus against every installed interface.

python -I tests/corpus/run.py            each interface found in this environment
python -I tests/corpus/run.py cli http   only these, failing if one is missing

An outcome must equal the shared expectation or a listed difference. A listed
difference that no longer happens fails too, so the list can only shrink
honestly.
"""

import argparse
import sys
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adapters
import checks
import fuzz
from adapters import ADAPTERS
from cases import CASES, TYPES
from differences import DIFFERENCES

NEEDS = {
    "hug-cli": "hug_cli",
    "hug-http": "hug_http",
    "hug-mcp": "hug_mcp",
    "core": "hug._describe",
    "core-json": "hug._describe",
    "core-cli": "_hug_cli",
    "core-saved": "_hug_cli",
}


def installed():
    """Full Hug supplies five adapters. MCP also needs its optional SDK.

    Until hug-dev uses the shared classes itself, its own ones hide them.
    """
    found = []
    replaced = find_spec("_hug_dev") and __import__("_hug_dev").REPLACES
    for name in ADAPTERS:
        module = NEEDS.get(name, "hug._native")
        if "hug." in module and not find_spec("hug"):
            continue
        if name.startswith("core") and replaced:
            continue
        if find_spec(module) and (name != "mcp" or find_spec("mcp")):
            found.append(name)
    return found


def matches(outcome, expected):
    if outcome.kind != expected.kind:
        return False
    if expected.kind == "ok":
        return (
            type(outcome.detail) is type(expected.detail)
            and outcome.detail == expected.detail
        )
    return (expected.detail in (None, outcome.detail)) and (
        expected.message in outcome.message
    )


def applicable(adapter, case):
    if case.argv is not None:
        return adapter.typed_words
    if case in TYPES:
        return not adapter.typed_words
    # hug-cli alone has nothing to declare a rule with.
    return True


def check(name, rows=None):
    """Return problems, the differences seen and how many cases ran."""
    adapter = ADAPTERS[name](adapters.implementation(ADAPTERS[name]))
    alone = find_spec("hug") is None
    problems, seen, count = [], set(), 0
    try:
        for case in rows or (*CASES, *TYPES):
            if not applicable(adapter, case) or alone and case.module != "plain":
                continue
            count += 1
            outcome, ran = adapter.observe(case)
            known = next(
                (item for item in DIFFERENCES if item.covers(name, case)), None
            )
            if known is None:
                fine = matches(outcome, case.expect)
            else:
                seen.add(known)
                fine = matches(outcome, known.observed)
                if matches(outcome, case.expect):
                    problems.append(f"{name}: {case.id}: no longer differs")
                    continue
            if not fine:
                problems.append(
                    f"{name}: {case.id}: expected "
                    f"{(known.observed if known else case.expect)!r}, got {outcome!r}"
                )
            if case.expect.kind == "withheld":
                # A direct call has no rules, so this is the value to keep back.
                value = vars(adapter.modules[case.module])[case.function]
                if str(value(**case.python)) in adapter.public:
                    problems.append(f"{name}: {case.id}: showed the withheld result")
            if ran and outcome.kind in (
                "rejected",
                "unnamed",
                "refused",
                "returned_errors",
            ):
                problems.append(f"{name}: {case.id}: ran before rejecting")
    finally:
        adapter.close()
    if rows is None:
        problems += [
            f"{name}: nothing matches a listed difference: {item.reason}"
            for item in DIFFERENCES
            if name in item.interfaces
            and item not in seen
            and not (alone and item.module != "plain")
        ]
    return problems, seen, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", metavar="INTERFACE")
    parser.add_argument("--rounds", type=int, default=0, help="random functions")
    parser.add_argument("--seed", default="0", help="repeat one random comparison")
    args = parser.parse_args()
    if unknown := set(args.names) - ADAPTERS.keys():
        parser.error(f"unknown interface {', '.join(sorted(unknown))}")
    failed = False
    for name in args.names or installed():
        problems, seen, count = check(name)
        print(f"{name}: {count} cases, {len(seen)} listed differences", flush=True)
        for problem in problems:
            failed = True
            print("  " + problem)
    names = args.names or installed()
    others = {
        "descriptions": lambda: checks.descriptions(names),
        "results": lambda: checks.outputs(names),
    }
    if "cli" in names:
        others |= {
            "examples": checks.examples,
            "static spelling": checks.spelling,
            "sensitive names": checks.sensitive_names,
        }
        if (checks.ROOT / "crates").is_dir():
            others["sensitive words"] = checks.sensitive_words
    for label, run in others.items():
        problems = run()
        print(f"{label}: {len(problems)} problems", flush=True)
        failed |= bool(problems)
        for problem in problems:
            print("  " + problem)
    if args.rounds:
        # hug-http and hug-mcp bind too little to join. The cases cover them.
        names = [n for n in names if n not in adapters.FIXED]
        problems, count = fuzz.compare(
            names, seed=args.seed, rounds=args.rounds, each=12
        )
        print(f"random: {count} calls, seed {args.seed}, {len(problems)} problems")
        failed |= bool(problems)
        for problem in problems[:20]:
            print("  " + problem)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
