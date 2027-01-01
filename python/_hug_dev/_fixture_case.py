"""Run exactly one declared adapter against a reviewed disposable snapshot."""

import json
import subprocess
import sys
from pathlib import Path

from ._fixture_files import FileFixtureError
from ._fixtures import (
    _ADAPTERS,
    AdapterFailure,
    ExtensionSettingsError,
    _check,
    prepared,
    unavailable,
)
from ._requirements import verify
from ._worker import _handshake


def run(path, name, cli, number, adapter, revision, metadata):
    try:
        fixture, source, _, _, presentation, stub, extensions, current = prepared(
            path, name, cli
        )
        if revision != current:
            print("The test inputs changed. Review a fresh plan.", file=sys.stderr)
            return 2
        index = int(number)
        if str(index) != number or not 1 <= index <= len(fixture["cases"]):
            raise ValueError
        case = fixture["cases"][index - 1]
        if adapter not in _ADAPTERS or adapter not in case:
            raise ValueError
    except (FileFixtureError, ExtensionSettingsError) as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print(
            "Choose one case and adapter from a valid --interfaces --plan.",
            file=sys.stderr,
        )
        return 2
    if metadata:
        try:
            verify(metadata["requires_python"], metadata["dependencies"])
        except ValueError:
            print(
                "Check script requirements in the selected interpreter.",
                file=sys.stderr,
            )
            return 2
    if issue := unavailable(adapter):
        print(issue[1], file=sys.stderr)
        return 2
    try:
        passed = _check(
            cli,
            source,
            name,
            adapter,
            case,
            presentation,
            stub=stub,
            extensions=extensions,
        )
    except (AdapterFailure, OSError, ValueError, subprocess.TimeoutExpired):
        passed = False
    print(
        json.dumps({"version": 1, "case": index, "adapter": adapter, "passed": passed})
    )
    return int(not passed)


if __name__ == "__main__":
    file, function, executable, tag, number, adapter, revision, script = sys.argv[1:]
    _handshake(tag)
    sys.exit(
        run(
            Path(file),
            function,
            Path(executable),
            number,
            adapter,
            revision,
            json.loads(script),
        )
    )
