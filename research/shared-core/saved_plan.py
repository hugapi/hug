"""Save a live hug.Command as a plan, and as a launch module that needs only it.

python saved_plan.py isort.cli:sorting launch_isort.py
python saved_plan.py isort.cli:sorting launch_isort.py --check

The module belongs beside the application's package, not inside it. Importing
anything inside a package first imports the package. --check fails when the
saved plan no longer matches the live function, which is what CI would run.
"""

import argparse
import json
import sys
from importlib import import_module
from pathlib import Path

MODULE = '''"""Generated from {source}. Do not edit. Regenerate it with saved_plan.py."""

import sys

from hug import {core}

PLAN = {plan!r}


def main():
    return {core}.launch(PLAN)


if __name__ == "__main__":
    sys.exit(main())
'''


def item(field, section):
    flag = field.flag
    found = {"name": field.name, "kind": field.kind.__name__.lower()}
    found["section"] = section
    found |= {
        "flags": list(flag.names),
        "negatives": list(flag.negative_names),
        "required": field.required,
        "many": field.many,
        "choices": list(flag.choices),
        "implicit": flag.implicit,
        "exclusive": flag.exclusive or None,
        "help": field.help_text or flag.help or "",
    }
    return found


def describe(command, handler=None):
    """Read what the Python parser already understood. Never call the handler."""
    function = command.handler
    if handler is None:
        handler = f"{function.__module__}:{function.__qualname__}"
    placed = [
        (field, section)
        for section, fields in command.groups.items()
        for field in fields
    ]
    order = {name: at for at, name in enumerate(command._order)}
    builtin = {id(command.flags["--help"]): -2}
    if command.version is not None:
        builtin[id(command.flags["--version"])] = -1
    placed.sort(key=lambda pair: builtin.get(id(pair[0]), order.get(pair[0].name, 0)))
    usage = command.usage
    return {
        "plan": 1,
        "handler": handler,
        "description": command.description or "",
        "usage": usage if usage is None or isinstance(usage, str) else list(usage),
        "version": command.version,
        "abbreviate": command.abbreviate,
        "repeat_last": command.repeat == "last",
        "error_format": command.error_format,
        "leading": command._first,
        "items": [item(field, section) for field, section in placed],
    }


def load(source):
    module, name = source.split(":")
    return getattr(import_module(module), name)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", help="module:command")
    parser.add_argument("output", type=Path)
    parser.add_argument("--handler", help="module:function to call instead")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--pure", action="store_true", help="launch without Rust")
    args = parser.parse_args()
    from hug import _core

    plan = json.dumps(describe(load(args.source), args.handler)).encode()
    # The core writes the saved form, so only one implementation defines it.
    saved = _core.save(plan)
    text = MODULE.format(
        source=args.source,
        core="_launch" if args.pure else "_core",
        # Bytecode stores a dict literal, so Python needs no JSON to read one.
        plan=json.loads(saved) if args.pure else saved.encode(),
    )
    if not args.check:
        args.output.write_text(text)
    elif args.output.read_text() != text:
        sys.exit(f"{args.output} differs from {args.source}. Generate it again.")


if __name__ == "__main__":
    main()
