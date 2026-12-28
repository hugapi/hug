"""Inspect or explicitly run one library selection through the shared forms."""

import json
import sys

from ._explorer import Explorer, type_details


def describe(target):
    explorer = Explorer(target)
    if not explorer.symbol:
        raise ValueError(
            f"Choose one callable. Browse with hug library {target} --forms."
        )
    data = explorer.catalog()
    (form,) = data.pop("symbols")
    return explorer, dict(form, **data)


def _installed(query, words):
    from ._distributions import discover

    distributions = discover(query)
    if words == ("--json",):
        print(json.dumps({"version": 2, "distributions": distributions}))
        return
    if not distributions:
        print(
            "No matching distributions. Check HUG_PYTHON or try hug library --installed."
        )
    for item in distributions:
        commands = ", ".join("hug library " + root for root in item["roots"])
        print(item["name"], "·", commands or "No visible public import root.")


def _catalog(target, words, only):
    from .library import forms

    try:
        data = forms(target)
    except ValueError as error:
        raise ValueError(
            f"{error}\nTry hug library --installed or choose --root DIRECTORY. See hug library --help."
        ) from error
    if only and data.get("module", target) == target:
        raise ValueError(
            "Use --only with a qualified callable such as calendar.isleap."
        )
    if words == ("--json",):
        print(json.dumps(data))
        return
    if words:
        raise ValueError("Use hug library MODULE --forms [--json].")
    if "modules" in data:
        for entry in data["modules"]:
            print(entry["name"], entry["reason"])
        return
    print(data["module"], "·", data["origin"])
    for child in data["children"]:
        print("  hug library", child)
    for item in data["symbols"]:
        print(
            item["name"] + item["signature"],
            "·",
            item["reason"] or "Review before running.",
        )
    for diagnostic in data["diagnostics"]:
        print(diagnostic)


def _inputs(fields, words):
    names = {p["name"]: p for p in fields}
    operands = []
    values = {}
    variadic = None
    tails = {}
    literal = False
    words = iter(words)
    for word in words:
        if not literal and word == "--":
            literal = True
            continue
        if not literal and word.startswith("--"):
            key, sep, value = word[2:].partition("=")
            key = key.replace("-", "_")
            null = not sep and word.startswith("--null-") and key not in names
            if null:
                key = key.removeprefix("null_")
            if key not in names:
                raise ValueError(
                    f"Unknown option --{key}. Review the signature with hug inspect."
                )
            if names[key]["kind"] == "POSITIONAL_ONLY":
                raise ValueError(f"Supply {key} positionally.")
            if null:
                if names[key]["required"] or names[key]["kind"].startswith("VAR_"):
                    raise ValueError(f"{key} needs a value.")
                value = None
            elif not sep:
                value = next(words, None)
                if value is None:
                    raise ValueError(f"Supply a value for --{key}.")
        else:
            operands.append(word)
            continue
        if key in values:
            raise ValueError(f"Supply {key} only once.")
        values[key] = value
    # Constructor and method are two Python calls. Reserve required method
    # operands before assigning optional constructor fields (e.g. Context.add).
    fields = [
        p
        for p in fields
        if p["kind"] in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD", "VAR_POSITIONAL")
    ]
    # Forms show the minimum call first. With extra operands the CLI also
    # accepts explicit receiver values before the method, including *args.
    fields.sort(key=lambda p: not p["name"].startswith("new."))
    required = sum(
        p["required"] and not p["name"].startswith("new.") and p["name"] not in values
        for p in fields
    )
    positional = iter(fields)
    for i, word in enumerate(operands):
        field = variadic or next(positional, None)
        while (
            field
            and field["name"].startswith("new.")
            and (
                field["name"] in values
                or not field["required"]
                and len(operands) - i <= required
            )
        ):
            variadic = None
            field = next(positional, None)
        if field is None:
            raise ValueError(
                "Too many positional inputs. Supply keyword-only inputs with --name VALUE."
            )
        key = field["name"]
        if field["kind"] == "VAR_POSITIONAL":
            variadic = field
            tail = tails.setdefault(key, [])
            try:
                tail.append(json.loads(word))
            except json.JSONDecodeError:
                tail.append(word)
            continue
        if key in values:
            raise ValueError(f"Supply {key} only once.")
        values[key] = word
    for key, tail in tails.items():
        if key in values:
            raise ValueError(f"Supply {key} only once.")
        values[key] = json.dumps(tail)
    return values


def main(action, target, *words):
    if action == "installed":
        return _installed(target, words)
    if action in ("forms", "only"):
        return _catalog(target, words, action == "only")
    explorer, form = describe(target)
    # An actual null_* parameter still consumes the next word, including
    # a grant-looking value. The overload can be selected later in argv.
    literal_options = {
        "--" + field["name"].replace("_", "-")
        for variant in (form, *form.get("variants", ()))
        for field in variant["parameters"]
        if field["name"].startswith("null_")
    }
    options = {}
    remaining = iter(words)
    words = []
    for option in remaining:
        if option == "--":
            words.extend([option, *remaining])
            break
        if option not in {"--json", "--trust-library", "--overload"}:
            words.append(option)
            if (
                option.startswith("--")
                and (
                    not option.startswith("--null-")
                    or option.replace("_", "-") in literal_options
                )
                and "=" not in option
            ):
                # A named input consumes its value even when it resembles
                # an invocation grant. Never reinterpret that value as trust.
                value = next(remaining, None)
                if value is not None:
                    words.append(value)
            continue
        if option in options:
            raise ValueError(f"Supply {option} only once.")
        options[option] = True
        if option == "--overload":
            number = next(remaining, "")
            if not number.isdecimal():
                raise ValueError("Choose an overload by number, starting at 1.")
            index = int(number) - 1
            if not 0 <= index < len(form.get("variants", [])):
                raise ValueError("Choose a listed overload.")
            form.update(form["variants"][index])
            options["variant"] = index
    if action == "run" and words in (["--help"], ["-h"]):
        action = "inspect"
    if action == "inspect":
        if "--json" in options:
            print(json.dumps(form))
        else:
            print(target + form["signature"])
            print(form["origin"], "·", form["source"])
            if form.get("defined_in"):
                print("Defined in", form["defined_in"] + "." + form["original"])
            if form.get("line"):
                print("Declaration line", form["line"], "·", form["source"])
            for index, variant in enumerate(form.get("variants", []), 1):
                print(f"  --overload {index}  {variant['signature']}")
            for field in form["parameters"]:
                name = field["name"]
                if field["kind"] == "KEYWORD_ONLY":
                    name = "--" + name.replace("_", "-")
                print(
                    " ",
                    name,
                    "·",
                    field["control"],
                    "·",
                    "required" if field["required"] else "optional",
                )
                if field["kind"] == "VAR_POSITIONAL":
                    print(
                        f"    Supply separate arguments or --{name.replace('_', '-')} "
                        "followed by a JSON array."
                    )
                for detail in type_details(field):
                    print("    " + detail)
            for detail in type_details(form.get("return_type", {})):
                print("  Return · " + detail)
            for line in [form["doc"], *form["diagnostics"], form["reason"]]:
                if line:
                    print(line)
            if explorer.external:
                print(
                    "Review the origin before using --trust-library. Imports and calls can execute code."
                )
        return
    if action != "run":
        raise ValueError("Choose inspect or run.")
    if (
        explorer.external
        and "--trust-library" not in options
        and sys.stdin.isatty()
        and sys.stderr.isatty()
    ):
        print(
            f"Run {target} from {form['origin']}? Imports and calls can execute code with your account permissions.",
            file=sys.stderr,
        )
        print(
            "Type RUN to trust this call, or press Enter to cancel: ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        if sys.stdin.readline().strip() != "RUN":
            raise ValueError("Cancelled before import.")
        options["--trust-library"] = True
    if explorer.external and "--trust-library" not in options:
        raise ValueError(
            f"Review {form['origin']} with hug inspect {target}. Imports and calls can execute code. Add --trust-library to run this selection."
        )
    if form["reason"]:
        raise ValueError(form["reason"])
    message = {
        "action": "run",
        "module": explorer.module,
        "symbol": explorer.symbol,
        "trust": "--trust-library" in options,
        "values": _inputs(form["parameters"], words),
    }
    if "variant" in options:
        message["variant"] = options["variant"]
    explorer.local_results = True
    reply = explorer.request(message)
    if "error" in reply:
        raise ValueError(reply["error"])
    if "--json" in options:
        print(json.dumps(reply))
    else:
        print(reply["display"])
        if reply["truncated"]:
            print("Showing a bounded preview.", file=sys.stderr)
            if hint := reply.get("guidance"):
                print(hint, file=sys.stderr)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, RecursionError) as exc:
        print(f"hug: {exc}", file=sys.stderr)
        sys.exit(2)
