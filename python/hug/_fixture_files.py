"""Reject known file pickers before a scalar UI fixture can import the app."""

import subprocess


class FileFixtureError(ValueError):
    """A value-free diagnostic safe to show during review and execution."""


def check_files(cli, path, name, fixture, *, source=None, stub=None):
    """Inspect the same frozen bytes that the disposable adapters receive."""
    from ._fixtures import _FORMS, _json, _process

    if fixture["version"] != 1:
        return
    for index, case in enumerate(fixture["cases"], 1):
        adapter = next((key for key in _FORMS if key in case), None)
        if adapter:
            break
    else:
        return
    try:
        result = _process(
            [cli, "inspect", f"case.py:{name}", "--json"],
            "inspect",
            source if source is not None else path.read_bytes(),
            stub=stub,
        )
        if result.returncode:
            raise ValueError
        description = _json(result.stdout)
        if description["name"] != name or not isinstance(description["fields"], list):
            raise ValueError
        file_input = description.get("unresolved_file_hint") or any(
            field["control"] == "file" or "file" in field
            for field in description["fields"]
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        raise FileFixtureError(
            "Cannot check UI inputs. Review hug inspect TARGET --json. No examples ran."
        ) from None
    if file_input:
        raise FileFixtureError(
            f"case {index} {adapter}: Version 1 UI fixtures cannot select files for hug.File. "
            "Test the file picker manually or use a function with text or boolean inputs. "
            "No examples ran."
        )
