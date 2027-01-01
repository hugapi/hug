"""Hold hug-cli on the shared core to today's hug-cli, on isort's real commands.

python stage1.py build ISORT_CHECKOUT WHEELS OUTPUT
OUTPUT/core/env/bin/python -I stage1.py compare TODAY [--rounds 40000]
python stage1.py time OUTPUT TODAY [--samples 30]

WHEELS holds the hug and hug-cli wheels from packages/. TODAY is the today
folder from isort_case.py.
"""

import argparse
import os
import random
import statistics
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from compare_isort import PROG, observe, random_words
from isort_case import VERSION, install, package, run
from layout import write_wheel
from measure_isort import CASES, TODAY, timed

HUG = "3.0.0a3"
COMMANDS = {
    "launch_isort": "isort.cli:sorting",
    "launch_isort_identify": "isort.cli:identification",
}


def build(args):
    """Use the public commands only: import hug and python -m hug save."""
    folder = args.output.resolve() / "core"
    python, needs = folder / "env/bin/python", [f"hug-cli=={HUG}"]
    links = [args.wheels.resolve()]
    run("uv", "venv", "-q", "--clear", "-p", sys.executable, folder / "env")
    files = package(args.checkout)
    source = files["isort/cli.py"].replace(b"from hug_cli import", b"from hug import")
    files["isort/cli.py"] = source
    wheel = write_wheel(folder / "draft", "isort", VERSION, files, requires=needs)
    install(python, wheel, links=links)
    for module, command in COMMANDS.items():
        target = folder / f"{module}.py"
        run(python, "-I", "-m", "hug", "save", command, target)
        run(python, "-I", "-m", "hug", "save", command, target, "--check")
        files[target.name] = target.read_bytes()
    scripts = {
        "isort": "launch_isort:main",
        "isort-identify-imports": "launch_isort_identify:main",
    }
    wheel = write_wheel(
        folder / "wheel", "isort", VERSION, files, requires=needs, scripts=scripts
    )
    install(python, wheel, links=links)
    run(python, "-m", "compileall", "-q", folder / "env/lib")


def compare(args):
    """Parse the same words with both, and compare output, status and values."""
    import launch_isort
    import launch_isort_identify
    from isort import cli

    from _hug_cli import _launch

    (site,) = (args.today / "env/lib").glob("python*/site-packages")
    sys.path.append(str(site))  # Only hug_cli and hug_core are missing here.
    source = (
        Path(cli.__file__).read_text().replace("from hug import", "from hug_cli import")
    )
    old = types.ModuleType("isort._today")
    old.__file__ = cli.__file__
    sys.modules[old.__name__] = old
    exec(compile(source, "today", "exec"), vars(old))  # noqa: S102 - isort's own file
    sys.argv[0] = PROG
    rng, problems, count = random.Random(args.seed), [], 0
    plans = {
        "sorting": launch_isort.PLAN,
        "identification": launch_isort_identify.PLAN,
    }

    def same(given, left, right):
        nonlocal count
        count += 1
        if left != right:
            problems.append((given, left, right))

    for name, plan in plans.items():
        today = getattr(old, name)
        for columns in (*range(1, 241), 1000):
            os.environ["COLUMNS"] = str(columns)
            same(
                (name, columns),
                today.format_help(PROG),
                _launch.format_help(plan, PROG, columns),
            )
        os.environ["COLUMNS"] = "90"

        def both(argv, today=today, plan=plan, name=name):
            left = observe(lambda: today.parse_args(argv))
            same((name, argv), left, observe(lambda: _launch.parse(plan, argv, PROG)))

        for flag in today.flags:
            for value in ((), ("2",), ("a b",), ("one.py", "two.py")):
                both([flag, *value])
            for length in range(1, len(flag) + 1):
                both([flag[:length], "3"])
            both([f"{flag}=3"])
        for _ in range(args.rounds):
            both(list(random_words(rng, today)))
        both([f"file{n}.py" for n in range(5000)])
    print(f"{count} comparisons, {len(problems)} differ")
    for given, left, right in problems[:12]:
        print(ascii(given), ascii(left)[:600], ascii(right)[:600], sep="\n   ")
    return bool(problems)


GREET = """
from typing import Annotated
import hug

def greet(*, name: str = "you") -> None:
    print("Hello", name)

@hug.require(lambda count: count != 13, field="count", message="Not thirteen.")
@hug.ensure(lambda result: result is None)
def ruled(*, count: Annotated[int, hug.Range(ge=1)], name: str = "you") -> None:
    print("Hello", name)

"""
LIGHT = """
import hug

def greet(*, name: str = "you") -> None:
    print("Hello", name)

"""
# A command made in the function's own module is built on every import.
APP_COMMANDS = """
import app
import hug

greeting = hug.Command(app.greet)
checked = hug.Command(app.ruled)
"""
LIGHT_COMMANDS = """
import hug
import light

greeting = hug.Command(light.greet)
staff = hug.Group("staff", requires=lambda: True)
staff.cli(light.greet)
group = hug.Group()
group.include(staff)
"""


def measure(args):
    new, old = args.output.resolve() / "core", args.today.resolve()
    python = new / "env/bin/python"
    rows = {("python", "starts and exits"): ([python, "-c", "pass"], 0)}
    for case, (words, status) in CASES.items():
        rows["today", case] = ([old / "env/bin/isort", *words], status)
        rows["core", case] = ([new / "env/bin/isort", *words], status)
    times = {key: [] for key in rows}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "sorted.py").write_text("import os\nimport sys\n")
        (root / "app.py").write_text(GREET)
        (root / "light.py").write_text(LIGHT)
        os.chdir(folder)
        (root / "app_commands.py").write_text(APP_COMMANDS)
        (root / "light_commands.py").write_text(LIGHT_COMMANDS)
        for name in ("light:greeting", "light:group", "app:greeting", "app:checked"):
            source = name.replace(":", "_commands:")
            run(python, "-m", "hug", "save", source, f"{name.replace(':', '_')}.py")
        (root / "greet.py").write_text(
            'def greet(*, name: str = "you") -> None:\n    print("Hello", name)\n'
        )
        (root / "today.py").write_text(TODAY)
        (root / "live.py").write_text(TODAY.replace("hug_cli", "hug"))
        for key, command in {
            ("today", "run greet"): [old / "env/bin/python", "today.py"],
            ("core", "run greet"): [python, "live.py"],
            ("saved", "run greet"): [python, "light_greeting.py"],
            ("saved", "same, guarded group"): [
                python,
                "light_group.py",
                "staff",
                "greet",
            ],
            ("saved", "same, app uses typing"): [python, "app_greeting.py"],
            ("saved", "same, and has 3 rules"): [
                python,
                "app_checked.py",
                "--count=2",
            ],
        }.items():
            rows[key], times[key] = (command, 0), []
        for sample in range(args.samples + 2):
            answers = {}
            for (variant, case), (command, status) in rows.items():
                elapsed, *answer = timed(command, status, folder)
                if variant != "python" and answers.setdefault(case, answer) != answer:
                    raise SystemExit(f"{variant}: {case} gave another answer")
                if sample >= 2:
                    times[variant, case].append(elapsed)
    for (variant, case), found in times.items():
        found.sort()
        late = found[int(len(found) * 0.95)]
        print(f"{case:24}{variant:8}{statistics.median(found):8.1f} ms{late:8.1f} p95")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    kinds = parser.add_subparsers(required=True)
    for name, call, folders in (
        ("build", build, ("checkout", "wheels", "output")),
        ("compare", compare, ("today",)),
        ("time", measure, ("output", "today")),
    ):
        kind = kinds.add_parser(name)
        kind.set_defaults(call=call)
        for folder in folders:
            kind.add_argument(folder, type=Path)
        kind.add_argument("--rounds", type=int, default=40_000)
        kind.add_argument("--seed", type=int, default=1)
        kind.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    return args.call(args)


if __name__ == "__main__":
    sys.exit(main())
