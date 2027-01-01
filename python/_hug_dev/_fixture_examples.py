"""Explicitly replay public assertions without reading or writing fixtures."""

import json
import sys
from pathlib import Path

from . import _fixtures as fixtures
from ._example_suite import ADAPTERS
from ._fixture_files import FileFixtureError
from ._fixture_plan import show
from ._fixture_report import Report
from ._worker import _handshake


def prepare(path, name, cli, selection, failures=False):
    adapters = list(ADAPTERS) if selection == "all" else selection.split(",")
    if len(set(adapters)) != len(adapters) or not set(adapters) <= set(
        fixtures._ADAPTERS
    ):
        raise ValueError("Choose all or distinct comma-separated interface names.")
    source = path.read_bytes()
    stub = fixtures._adjacent_stub(path)
    description, companion = fixtures._examples(
        cli, path, source, name, stub, suite=True
    )
    catalog = description["examples"]["cases"]
    fields = description["fields"]
    if failures and any("correction" in example for example in catalog):
        # Additional decorators may reject the input before the function runs.
        # A public correction alone cannot prove which layer produced it.
        from ._example_suite import standalone_assertions

        standalone_assertions(source, name)
    cases = []
    omissions = {"doctest": 0, "input": 0, "raises": 0}
    origins = []
    named = {}
    for example in catalog:
        if example["source"] not in ("decorator", "companion") or (
            example["expectation"]["kind"] != "returns"
            and not (failures and "correction" in example)
        ):
            omissions[
                "doctest"
                if example["source"] == "doctest"
                else example["expectation"]["kind"]
            ] += 1
            continue
        case, named[len(cases) + 1] = fixtures._expand_example(
            example, fields, adapters, failures=failures
        )
        fixtures._validate_inputs(case, fields)
        cases.append(case)
        origins.append(example["source"])
    if not cases:
        raise ValueError(
            "Declare a public @hug.example or companion case with a returns expectation. "
            "To replay a saved SUITE fixture, use --interfaces without --examples."
        )
    fixture = {
        "omissions": omissions,
        "version": 1,
        "cases": cases,
        "origins": origins,
        "excluded": len(catalog) - len(cases),
    }
    return fixtures._snapshot(
        path,
        name,
        cli,
        source,
        stub,
        fixture,
        b"examples\0" + selection.encode() + (b"\0failures" if failures else b""),
        named,
        companion,
    )


def run(path, name, cli, metadata, selection, mode, failures=False):
    report = Report(mode != "text")
    try:
        if mode not in ("plan", "json", "text"):
            raise ValueError("Choose plan, json or text.")
        snapshot = prepare(path, name, cli, selection, failures)
    except (fixtures.UnsupportedFixture, FileFixtureError) as error:
        return report.finish("unsupported", diagnostic=str(error))
    except (OSError, RecursionError, UnicodeError):
        return report.finish(
            "not_executed",
            diagnostic="Check the script, adjacent stub and public examples.",
        )
    except ValueError as error:
        return report.finish("not_executed", diagnostic=str(error))
    fixture, _, named, selected, presentation, _, _, revision = snapshot
    if mode == "plan":
        return show(fixture, named, selected, presentation, revision)
    if mode == "text" and fixture["excluded"]:
        print(f"Excluded {fixture['excluded']} drafts, exception examples or doctests.")
    report.excluded = fixture["excluded"]
    return fixtures._execute(
        path,
        name,
        cli,
        report,
        snapshot,
        metadata,
        options=f" --examples {selection}"
        + (" --include-failures" if failures else ""),
    )


if __name__ == "__main__":
    file, function, executable, tag, script, selection, mode, *options = sys.argv[1:]
    _handshake(tag)
    sys.exit(
        run(
            Path(file),
            function,
            Path(executable),
            json.loads(script),
            selection,
            mode,
            options == ["--include-failures"],
        )
    )
