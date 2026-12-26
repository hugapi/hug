"""Review an interface fixture without importing the project or starting adapters."""

import json
import sys
from pathlib import Path

from ._fixtures import _ADAPTERS, _prepared
from ._worker import _handshake


def plan(path: Path, name: str, cli: Path) -> int:
    sidecar = path.with_suffix(f".{name}.hug.json")
    try:
        fixture, _, named, _, presentation = _prepared(path, name, cli, sidecar)
    except FileNotFoundError:
        print(
            "Missing fixture. Declare disposable cases in FILE.FUNCTION.hug.json.",
            file=sys.stderr,
        )
        return 2
    except (OSError, ValueError, RecursionError):
        # JSON and filesystem diagnostics may contain private fixture data.
        print(
            "Cannot plan this fixture. Check the version, cases, examples and display settings.",
            file=sys.stderr,
        )
        return 2
    report = {
        "version": 1,
        "executed": False,
        "requires_trust": True,
        "external_effects": "unknown",
        "reset": "fresh_process_and_directory_per_check",
        "runtime_checked": False,
        "doctest": not named,
        "docs": "docs" in fixture,
        "presentation": presentation is not None,
        "cases": [
            {
                "index": index,
                "source": "example" if index in named else "explicit",
                "adapters": [key for key in _ADAPTERS if key in case],
                "expectation": "error" if "error" in case else "returns",
            }
            for index, case in enumerate(fixture["cases"], 1)
        ],
    }
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    source, function, executable, protocol = sys.argv[1:]
    _handshake(protocol)
    sys.exit(plan(Path(source), function, Path(executable)))
