"""A small interface that Hug does not know about, on the core's public API.

It asks for each input on a line of its own and prints the result. It needs
only `hug`, names no private module and never repeats a rule. A new interface
can start from the same three steps: describe, read, call.
"""

import sys

import hug


def about(item, rules):
    """Say what an input needs before anyone answers."""
    notes = [item.get("help"), item.get("requirement")]
    if "choices" in item:
        notes.append("Choose " + " or ".join(map(str, item["choices"])) + ".")
    if "default" in item:
        notes.append(f"Leave empty for {item['default']!r}.")
    for rule in rules:
        if rule["field"] == item["name"]:
            custom = rule["kind"] == "custom"
            notes.append(rule["message"] if custom else rule["text"])
    return " ".join(filter(None, notes))


def ask(function, answer=input, show=print):
    """Ask until the answers are right. Return the result, or None if withheld."""
    prepared = hug.prepare(function)
    described = prepared.description
    show(described["text"])
    for example in described["examples"]:
        show(f"For example: {example['inputs']}")
    values = {}
    waiting = [item["name"] for item in described["inputs"]]
    while True:
        for item in described["inputs"]:
            if item["name"] not in waiting:
                continue
            values.pop(item["name"], None)
            note = about(item, described["rules"])
            line = answer(f"{item['name']} ({item['kind']}) {note}\n> ")
            if line:
                many = item.get("many")
                values[item["name"]] = line.split(",") if many else line
        try:
            return prepared.call(values, "text")
        except hug.InputError as error:
            show(f"{error.field}: {error.message}")
            # Ask for the input at fault again, and keep the other answers.
            waiting = [error.field]
        except hug.GuaranteeError as error:
            show(str(error))
            return None


if __name__ == "__main__":
    from wrapping import wrap

    print(ask(wrap), file=sys.stdout)
