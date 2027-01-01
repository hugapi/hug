"""Save a command, so that it starts without reading the live function.

python -m hug save orders:main launch_orders.py
python -m hug save orders:main launch_orders.py --check

orders:main is a hug.Command or hug.Group. Point the entry point of the package
at launch_orders:main. Keep that module beside the application's package, not
inside it, because importing anything inside a package imports the package
first. --check changes nothing and fails when the file is out of date. Run it
where the project is tested.
"""

import sys
from pathlib import Path

from hug import Group

from ._command import Command, plan
from ._launch import resolve

MARK = '"""Saved from ', ' by python -m hug save. Do not edit."""'
MODULE = '''"""Saved from {source} by python -m hug save. Do not edit."""

import sys

from hug import run_saved

PLAN = {plan}


def main():
    return run_saved(PLAN, source={source!r})


if __name__ == "__main__":
    sys.exit(main())
'''


def _literal(value, depth=0):
    """One entry on each line, so a change to the command reads well in a diff."""
    if isinstance(value, str):
        return str.__repr__(value)  # An enumeration would write its own name.
    if not isinstance(value, (dict, list)) or not value:
        return repr(value)
    if isinstance(value, dict):
        lines = [
            f"{_literal(key)}: {_literal(part, depth + 1)}"
            for key, part in value.items()
        ]
    else:
        lines = [_literal(part, depth + 1) for part in value]
    left, right = ("{", "}") if isinstance(value, dict) else ("[", "]")
    if depth >= 3:
        return left + ", ".join(lines) + right
    inner = "    " * (depth + 1)
    body = "".join(f"{inner}{line},\n" for line in lines)
    return f"{left}\n{body}{inner[4:]}{right}"


def saved(source: str) -> str:
    """Return the launch module for module:command."""
    module, _, path = source.partition(":")
    if not all(name.isidentifier() for name in (*module.split("."), *path.split("."))):
        raise ValueError("Name a command as module:name.")
    command = resolve(source)
    if not isinstance(command, (Command, Group)):
        raise TypeError(f"{source} is not a hug.Command or hug.Group.")
    found = plan(command)
    if _builds_records(found):
        # A saved plan is plain data, and would not notice a change of the class.
        raise TypeError("A command that takes a record cannot be saved.")
    return MODULE.format(source=source, plan=_literal(found))


def _builds_records(plan):
    return any("." in item["name"] for item in plan.get("items", ())) or any(
        map(_builds_records, plan.get("commands", {}).values())
    )


def main(argv=None):
    words = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in words
    words = [word for word in words if word != "--check"]
    if len(words) != 3 or words[0] != "save" or any(w.startswith("-") for w in words):
        print(
            "usage: python -m hug save module:command output.py [--check]",
            file=sys.stderr,
        )
        return 0 if words in (["-h"], ["--help"]) else 2
    _, source, output = words
    sys.path.insert(0, "")
    try:
        text = saved(source)
    except (TypeError, ValueError, ImportError, AttributeError) as error:
        print(f"hug: {error}", file=sys.stderr)
        return 2
    path = Path(output)
    try:
        before = path.read_text(encoding="utf-8") if path.exists() else None
        if not check:
            first = (before or "").partition("\n")[0]
            if before is not None and not (
                first.startswith(MARK[0]) and first.endswith(MARK[1])
            ):
                print(f"hug: {output} was not written by hug save.", file=sys.stderr)
                return 2
            path.write_text(text, encoding="utf-8")
            return 0
    except (OSError, UnicodeDecodeError) as error:
        print(f"hug: {output}: {error}", file=sys.stderr)
        return 2
    if before != text:
        print(
            f"hug: {output} is out of date. Run: python -m hug save {source} {output}",
            file=sys.stderr,
        )
        return 1
    return 0
