"""Review an interface fixture without importing the project or starting adapters."""

import json
import sys
from pathlib import Path

from ._fixture_files import FileFixtureError
from ._fixture_report import EVIDENCE, binding_notes
from ._fixtures import _ADAPTERS, _SESSIONS, ExtensionSettingsError, prepared
from ._worker import _handshake


def _summary(index, case, named):
    if "_page" in case:
        source, expectation = "page", "state"
    else:
        source = "example" if index in named else "explicit"
        expectation = "error" if "error" in case else "returns"
    return {
        "index": index,
        "source": source,
        "adapters": [key for key in _ADAPTERS if key in case],
        "expectation": expectation,
        **(
            {
                "category": "input_error",
                "assert_field": case["error"]["field"] is not None,
                "assert_message": case["error"]["message"] is not None,
            }
            if "_example" in case and "error" in case
            else {}
        ),
    }


def plan(path: Path, name: str, cli: Path) -> int:
    try:
        fixture, _, named, selected, presentation, _, _, revision = prepared(
            path, name, cli
        )
    except FileNotFoundError:
        print(
            "Missing fixture. Declare disposable cases in FILE.FUNCTION.hug.json.",
            file=sys.stderr,
        )
        return 2
    except (FileFixtureError, ExtensionSettingsError) as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        # JSON and filesystem diagnostics may contain private fixture data.
        print(
            "Cannot plan this fixture. Check the version, cases, examples and display settings.",
            file=sys.stderr,
        )
        return 2
    return show(fixture, named, selected, presentation, revision)


def show(fixture, named, selected, presentation, revision):
    page = fixture["version"] == 2
    report = {
        "version": fixture["version"],
        "revision": revision,
        "executed": False,
        "requires_trust": True,
        "external_effects": "unknown",
        "reset": "fresh_process_and_directory_per_check",
        "runtime_checked": False,
        "doctest": not page and not named,
        "docs": "docs" in fixture,
        "presentation": presentation is not None,
        "cases": [
            _summary(index, case, named)
            for index, case in enumerate(fixture["cases"], 1)
        ],
    }
    if notes := binding_notes(named):
        report["notes"] = notes
    if "origins" in fixture:
        report["excluded"] = fixture["excluded"]
        report["omissions"] = fixture["omissions"]
        report["calls"] = sum(len(case["adapters"]) for case in report["cases"])
        report["prerequisites"] = [
            item
            for key, item in (
                ("tui", "curses"),
                ("flutter", "hug[app]"),
                ("flutter_web", "hug[app] and loopback"),
                ("mcp", "hug[mcp-sdk]"),
                ("browser", "hug[browser]"),
            )
            if key in selected
        ]
        for case, origin in zip(report["cases"], fixture["origins"]):
            case["source"] = origin
    if selected.intersection(_SESSIONS) or "origins" in fixture:
        report["evidence"] = {
            key: EVIDENCE[key] for key in _ADAPTERS if key in selected
        }
    if page and any("native" in case for case in fixture["cases"]):
        report["native_contract"] = {
            "transport": "flutter_session",
            "reset": "intent_only",
            "focus": "intent_only",
            "refresh": "explicit_linked_read",
            "widget_checks": False,
        }
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    source, function, executable, protocol = sys.argv[1:]
    _handshake(protocol)
    sys.exit(plan(Path(source), function, Path(executable)))
