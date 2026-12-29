"""Review an editable adaptation without importing the selected package."""

import shlex
import sys

_TABLE_GUIDANCE = (
    "Both records and columns omit the DataFrame index, even if named. "
    "To include it, review its values and add .reset_index() before .to_dict() in Python."
)


def _ask(prompt):
    answer = input(prompt + " ").strip()
    if answer.lower() == "quit":
        raise EOFError
    return answer


def _choose(prompt, options):
    for index, label in enumerate(options, 1):
        print(f"  {index}. {label}")
    while True:
        answer = _ask(prompt)
        if not answer:
            return 0
        if answer in {str(n) for n in range(1, len(options) + 1)}:
            return int(answer) - 1
        print(f"Choose a number from 1 to {len(options)}, or type quit.")


def _configure(form):
    required = False
    if any(not p["required"] for p in form["parameters"]):
        required = bool(
            _choose(
                "Inputs [1]",
                [
                    "Keep editable optional inputs where supported",
                    "Only required inputs, leaving defaults to Python",
                ],
            )
        )
    names = _ask(
        "Decode JSON in which inputs? Enter names separated by spaces, or leave blank."
    ).split()
    choices = {
        "Keep the generated conversion": {},
        "Text with str()": {"result": "text"},
        "Array with tolist()": {"result": "array"},
        "Columns with to_dict(orient='list')": {"result": "columns"},
        "First 100 items of an iterable": {"result": "items"},
        "Bytes as hexadecimal": {"byte_format": "hex"},
        "Bytes as ASCII": {"byte_format": "ascii"},
        "Bytes as UTF-8": {"byte_format": "utf-8"},
        "One public attribute": {"field": None},
    }
    conversion = {}
    if not form.get("receiver_result"):
        print(
            "Choose only a conversion the library supports. It may run code and disclose data."
        )
        print(_TABLE_GUIDANCE)
        conversion = list(choices.values())[_choose("Result [1]", choices)]
        if "field" in conversion:
            conversion["field"] = _ask("Public attribute name")
    return dict(conversion, json_inputs=names, required_only=required)


def _command(args, options):
    command = ["hug", "adapt", args.target, "--output", str(args.output)]
    if args.design:
        command.append("--design")
    if args.construct:
        command.append("--construct")
    if args.overload:
        command.extend(["--overload", str(args.overload)])
    if options.get("required_only"):
        command.append("--required-only")
    for name in options.get("json_inputs", []):
        command.extend(["--json-input", name])
    for key, flag in (
        ("byte_format", "--bytes"),
        ("field", "--field"),
        ("result", "--result"),
    ):
        if options.get(key):
            command.extend([flag, options[key]])
    return shlex.join(command)


def review(args, form, render):
    """Return only the exact draft approved for an exclusive create."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError(
            "Use --guide in a terminal or inspect the source with --preview."
        )
    print(
        "The library has not been imported. Type quit at any prompt to leave without saving."
    )
    if args.design:
        print("Saving will also open the new wrapper in Studio.")
    options = {}
    try:
        while True:
            try:
                source = render(**options)
            except ValueError as error:
                if not options:
                    raise
                print(f"Cannot make this draft. {error}")
            else:
                print(source)
                print("Equivalent command")
                print(_command(args, options))
                while True:
                    action = _ask(
                        "Type save to create this file, edit to change conversions, or quit."
                    )
                    if action == "save":
                        return source
                    if action == "edit":
                        break
            options = _configure(form)
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled. No file written.")
        return None
