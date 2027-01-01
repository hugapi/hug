"""Try a named @hug.ensure on reviewed synthetic inputs. Research only."""

import argparse
import ast
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

from hug import _fixtures as fixtures
from hug._example_suite import ADAPTERS, check_fields
from hug._fixture_report import EVIDENCE
from hug._page_case import _public

# Run with -I so the project cannot shadow Hug or the standard library.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from domains import candidates, domain

CLI = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")

# Keep user output and exception details off the receipt channel. The installed
# Python boundary checks input and output contracts, unlike a bare direct call.
PYTHON = """
import json, os, sys, hug
from pathlib import Path
from hug import _worker
with os.fdopen(os.dup(1), 'wb') as receipt:
    os.dup2(2, 1)
    module = _worker._load(Path('case.py').resolve())
    function, _ = _worker._select(module, 'serve', sys.argv[1])[0]
    (predicate, names), = function.__hug_ensure__
    if predicate is not vars(module)[sys.argv[2]]:
        raise ValueError
    # A nested prepared call can raise the same GuaranteeError before this
    # predicate runs. Observe only this binding, once, in the disposable child.
    failures = []
    def observe(**kwargs):
        accepted = predicate(**kwargs)
        failures.append(accepted is False)
        return accepted
    function.__hug_ensure__ = ((observe, names),)
    prepared = hug.prepare(function)
    try:
        value = prepared.call(json.load(sys.stdin))
    except hug.InputError:
        outcome = ['rejected', None]
    except hug.GuaranteeError:
        if failures != [True]:
            raise
        outcome = ['rule_violation', None]
    else:
        if type(value) not in (int, bool):
            raise ValueError
        outcome = ['returned', value]
    receipt.write(json.dumps(outcome).encode())
"""


class Stop(Exception):
    """Only constant, public diagnostics may cross this boundary."""


def signature(source, name):
    tree = ast.parse(source)
    (fn,) = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    rules = []
    for expr in fn.decorator_list:
        while (
            isinstance(expr, ast.Call)
            and isinstance(expr.func, ast.Attribute)
            and expr.func.attr in ("named", "returns")
        ):
            expr = expr.func.value
        if not isinstance(expr, ast.Call):
            raise TypeError
        if ast.unparse(expr.func) == "hug.example":
            continue
        if (
            ast.unparse(expr.func) != "hug.ensure"
            or len(expr.args) != 1
            or not isinstance(expr.args[0], ast.Name)
        ):
            raise Stop(
                "Select a standalone function with one named @hug.ensure and only public examples."
            )
        rules.append(expr.args[0].id)
    if len(rules) != 1 or not _public(rules[0]) or rules[0] == name:
        raise Stop("No applicable rule. Declare one public, named @hug.ensure.")
    (predicate,) = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == rules[0]
    ]
    if predicate.decorator_list or fn.args.vararg or fn.args.kwarg:
        raise ValueError
    # Insert a one-use entry counter in the disposable copy only. Preserve
    # annotations, docstrings, source line numbers and the signature.
    statement = fn.body[int(ast.get_docstring(fn) is not None)]
    lines = source.splitlines(keepends=True)
    offset = sum(map(len, lines[: statement.lineno - 1])) + statement.col_offset
    if (
        statement.lineno == fn.lineno
        or lines[statement.lineno - 1][: statement.col_offset].strip()
    ):
        raise Stop("Use a multiline function body.")
    return rules[0], source[:offset], b"\n" + b"".join(lines[statement.lineno - 1 :])


def options():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("target", help="FILE.py:FUNCTION")
    parser.add_argument(
        "--adapters", required=True, help="python first, e.g. python,cli,http"
    )
    parser.add_argument("--effects", required=True, choices=["pure", "local"])
    parser.add_argument("--reset", choices=["empty-dir"])
    parser.add_argument(
        "--budget",
        type=int,
        required=True,
        help="maximum adapter attempts including shrink and replay",
    )
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument(
        "--values",
        default="{}",
        help="JSON lists of synthetic public values by parameter",
    )
    parser.add_argument(
        "--reject",
        action="store_true",
        help="check bounds rejection instead, using cli,http",
    )
    permission = parser.add_mutually_exclusive_group(required=True)
    permission.add_argument("--plan", action="store_true")
    permission.add_argument(
        "--review", help="approve this exact revision for disposable execution"
    )
    return parser.parse_args()


def prepare(args, report):
    file, name = args.target.rsplit(":", 1)
    path = Path(file).resolve(strict=True)
    adapters = args.adapters.split(",")
    if args.effects == "local" and not args.reset:
        raise Stop(
            "Local state requires --reset empty-dir. External effects are unsupported."
        )
    if len(set(adapters)) != len(adapters) or not len(adapters) <= args.budget <= 300:
        raise Stop(
            "Choose distinct adapters and a budget of one complete trial through 300 attempts."
        )
    if args.reject:
        if not set(adapters) <= {"cli", "http"}:
            raise Stop("Choose cli and/or http for --reject.")
    elif adapters[0] != "python" or not set(adapters) <= set(ADAPTERS):
        raise Stop("Choose python first, then optional interface suite adapters.")
    if not _public(name) or path.suffix != ".py" or fixtures._adjacent_stub(path):
        raise ValueError
    source = path.read_bytes()
    rule, before, after = signature(source, name)
    description, companion = fixtures._examples(
        CLI, path, source, name, None, suite=True
    )
    fields = description["fields"]
    check_fields(fields)
    if (
        not fields
        or not description["public"]
        or description["return_type"] not in ("int", "bool")
    ):
        raise ValueError
    values = fixtures._json(args.values)
    domains = {f["name"]: domain(f, values) for f in fields}
    if type(values) is not dict or values.keys() - domains.keys():
        raise ValueError
    if args.reject and not any(d.outside for d in domains.values()):
        raise Stop("No applicable input boundary.")
    report.update(
        target=name,
        rule="outside_bounds" if args.reject else rule,
        phase="binding" if args.reject else "postcondition",
        attempts_by_adapter=dict.fromkeys(adapters, 0),
        adapters={a: EVIDENCE[a] if a != "python" else "hug.prepare" for a in adapters},
        seed=args.seed,
        budget=args.budget,
        effects=args.effects,
        reset="fresh process and empty temporary directory per adapter",
        authority="trusted local code, no external effects, synthetic public inputs only",
    )
    report["revision"] = fixtures._revision(
        Path(__file__).read_bytes(),
        Path(__file__).with_name("domains.py").read_bytes(),
        os.fsencode(path),
        source,
        companion,
        json.dumps(report).encode(),
        args.values.encode(),
    )
    if args.plan:
        report["status"] = "plan"
        return
    if args.review != report["revision"]:
        raise Stop("Review a fresh plan. The approval is missing or stale.")
    for adapter in adapters:
        if issue := fixtures.unavailable(adapter):
            raise Stop(issue[1])
    search(
        report,
        fields,
        domains,
        description["examples"]["cases"],
        before,
        after,
        args.reject,
    )


def trial(report, fields, inputs, invalid, before, after, stage):
    name = report["target"]
    case, _ = fixtures._wire(fields, inputs, None, report["adapters"])
    if invalid:
        case.pop("expect")
        case["error"] = {"field": invalid, "code": "outside_bounds"}
    for adapter in report["adapters"]:
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root, "entry")
            guard = f"__import__('pathlib').Path({str(marker)!a}).touch(exist_ok=False)"
            source = before + guard.encode() + after
            report["attempts"] += 1
            report[stage] += 1
            report["attempts_by_adapter"][adapter] += 1
            try:
                if adapter == "python":
                    proc = fixtures._process(
                        [
                            sys.executable,
                            "-I",
                            "-B",
                            "-c",
                            PYTHON,
                            name,
                            report["rule"],
                        ],
                        adapter,
                        source,
                        json.dumps(inputs),
                    )
                    if proc.returncode:
                        raise Stop("Python could not check the rule. Details withheld.")
                    status, case["expect"] = fixtures._json(proc.stdout)
                    if status == "rejected" and marker.exists():
                        raise Stop(
                            "Input error after handler entry. The guarantee was not checked."
                        )
                    if status != "returned":
                        return status, adapter
                    passed = True
                elif adapter == "cli":
                    proc = fixtures._process(
                        [CLI, "run", f"case.py:{name}", *case["cli"]], adapter, source
                    )
                    proc.stderr = proc.stderr.removeprefix(
                        "A hug.ensure postcondition is opaque to source inspection. "
                        "Review the result check before trusted execution.\n"
                    )
                    try:
                        passed = fixtures._cli_matches(proc, case, name)
                    except json.JSONDecodeError:
                        passed = False
                else:
                    passed = fixtures._check(
                        CLI,
                        source,
                        name,
                        adapter,
                        case,
                        None,
                        stub=None,
                        extensions=None,
                    )
            finally:
                entered = marker.exists()
                report["calls"] += int(entered)
            if invalid and (entered or not passed):
                return "rejection_failed", adapter
            if not invalid and not entered:
                raise Stop(
                    "Adapter did not reach the handler. Check the binding and runtime."
                )
            if not passed:
                return "adapter_disagreement", adapter
    return ("rejected" if invalid else "passed"), None


def search(report, fields, domains, examples, before, after, reject):
    seen = set()

    def room():
        return report["attempts"] + len(report["adapters"]) <= report["budget"]

    def run(inputs, invalid, stage):
        seen.add(tuple(sorted(inputs.items())))
        return trial(report, fields, inputs, invalid, before, after, stage)

    for inputs, invalid in candidates(
        domains, examples, report["seed"], report["budget"], reject
    ):
        if not room():
            break
        if tuple(sorted(inputs.items())) in seen:
            continue
        outcome, adapter = run(inputs, invalid, "explore")
        if outcome in ("passed", "rejected"):
            report[outcome] += 1
            continue
        report.update(
            status=outcome, failed_adapter=adapter, counterexample=inputs, replayed=None
        )
        if outcome == "rule_violation":
            report.update(observed="withheld by hug.ensure", first=inputs)
            for key, d in domains.items():
                while room():
                    for value in d.smaller(inputs[key]):
                        smaller = inputs | {key: value}
                        if tuple(sorted(smaller.items())) in seen:
                            continue
                        if not room():
                            break
                        if run(smaller, None, "shrink") == (outcome, adapter):
                            inputs = report["counterexample"] = smaller
                            break
                    else:
                        break
        if room():
            replay_status, replay_adapter = run(inputs, invalid, "replay")
            report.update(
                replay_status=replay_status,
                replay_adapter=replay_adapter,
                replayed=(replay_status, replay_adapter) == (outcome, adapter),
            )
        report["replay_values"] = (
            {k: [v] for k, v in inputs.items()} if not invalid else None
        )
        return
    report["status"] = (
        "no_counterexample" if report["passed"] or reject else "inputs_rejected"
    )


def main():
    args = options()
    report = {
        "status": "incomplete",
        "attempts": 0,
        "calls": 0,
        "passed": 0,
        "rejected": 0,
        "explore": 0,
        "shrink": 0,
        "replay": 0,
        "scope": "Finite sample. Agreement does not establish correctness.",
    }
    try:
        prepare(args, report)
    except Stop as error:
        report["diagnostic"] = str(error)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        SyntaxError,
        RecursionError,
        subprocess.TimeoutExpired,
        fixtures.AdapterFailure,
    ):
        report["diagnostic"] = (
            "Check isolation, runtime and source. Use a standalone int/bool signature and in-domain values."
        )
    if "diagnostic" in report:
        report["incomplete"] = True
    print(json.dumps(report, indent=2))
    if "diagnostic" in report:
        return 2
    return int(report["status"] not in ("plan", "no_counterexample"))


if __name__ == "__main__":
    sys.exit(main())
