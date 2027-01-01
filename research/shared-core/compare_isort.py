"""Hold the saved-plan parsers to the live Python one on isort's own commands.

Run it inside an environment from isort_case.py, where both are installed:
python -I compare_isort.py [--rounds 40000] [--seed 1] [--pure]
"""

import argparse
import io
import json
import os
import random
import string
import sys
import textwrap
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PROG = "isort"
WORDS = (
    "a.py", "-", "", " ", "--", "-3", "-.5", "-x", "/v", "x y", "-z 1", "é.py",
    "bad\udcff.py", "--bad\udcff", "--settings-path=\udcfe", "--nope", "--nope=1",
    "--=x", "-=x", "auto", "312", "GRID", "3", "+3", "1_0", "٣", "0", "99999999999999999999",
    "-v\udcff", "-l\udcff", "--l\u2028", "a\nb", "--check=\x1b[1m", "--help", "-h", "--version",
)  # fmt: skip


def observe(call):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            result = call()
        except SystemExit as stop:
            return "exit", stop.code, out.getvalue(), err.getvalue()
    # repr keeps True and 1 apart, and the order of the values.
    return "values", repr(result), out.getvalue(), err.getvalue()


def random_words(rng, command):
    flags = list(command.flags)
    for _ in range(rng.choice((1, 1, 2, 2, 3, 5))):
        flag = rng.choice(flags)
        shape = rng.randrange(10)
        if shape < 4:
            yield flag
            if rng.random() < 0.6:
                yield rng.choice(WORDS)
        elif shape == 4:
            yield f"{flag}={rng.choice(WORDS)}"
        elif shape == 5:
            yield flag[: rng.randint(1, len(flag))]
        elif shape == 6:
            shorts = [f[1] for f in flags if len(f) == 2]
            yield "-" + "".join(rng.choices(shorts, k=rng.randint(1, 4)))
        elif shape == 7:
            yield flag[:2] + rng.choice(WORDS)
        elif shape == 8 and command.flags[flag].flag.choices:
            yield flag
            yield str(rng.choice(command.flags[flag].flag.choices))
        else:
            yield rng.choice(WORDS)


def random_text(rng):
    letters = string.ascii_letters[:8] + "é_19" + "-" * 6 + " " * 8 + ".,!?&'\"()\t\n/"
    return "".join(rng.choices(letters, k=rng.randint(0, 90)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rounds", type=int, default=40_000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--pure", action="store_true", help="test the Python launcher")
    args = parser.parse_args()
    from isort import cli
    from saved_plan import describe

    from hug import _core, _launch

    core = _launch if args.pure else _core
    rng = random.Random(args.seed)
    sys.argv[0] = PROG
    problems = []
    counts = {"values": 0, "help or version": 0, "mistake": 0}

    def same(kind, given, left, right):
        if left != right:
            problems.append((kind, given, left, right))

    for _ in range(args.rounds // 4):
        text, width = random_text(rng), rng.randint(1, 60)
        same("wrap", (text, width), textwrap.wrap(text, width), core.wrap(text, width))

    for name in ("sorting", "identification"):
        command = getattr(cli, name)
        plan = _core.save(json.dumps(describe(command)).encode()).encode()
        if args.pure:
            plan = json.loads(plan)
        for columns in (*range(1, 241), 1000):
            os.environ["COLUMNS"] = str(columns)
            same(
                "help", (name, columns),
                command.format_help(PROG), core.format_help(plan, PROG, columns),
            )  # fmt: skip
        os.environ["COLUMNS"] = "90"

        def both(argv, command=command, plan=plan, name=name):
            left = observe(lambda: command.parse_args(argv))
            right = observe(lambda: core.parse(plan, argv, PROG))
            same("argv", (name, argv), left, right)
            kind = "values" if left[0] == "values" else "mistake"
            counts[kind if left[1] != 0 else "help or version"] += 1

        for flag in command.flags:
            for value in ((), ("2",), ("a b",), ("one.py", "two.py")):
                both([flag, *value])
            for length in range(1, len(flag) + 1):
                both([flag[:length], "3"])
            both([f"{flag}=3"])
        for _ in range(args.rounds):
            both(list(random_words(rng, command)))
        # A hook can pass more files than one shared list holds today.
        both([f"file{n}.py" for n in range(5000)])
    print(f"{sum(counts.values())} command lines: {counts}, {len(problems)} differ")
    for kind, given, left, right in problems[:12]:
        print(kind, ascii(given), ascii(left)[:600], ascii(right)[:600], sep="\n   ")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
