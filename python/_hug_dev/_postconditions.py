"""Check an opt-in public result guarantee after a successful Hug invocation."""

import inspect

from hug._check import guarantee


def guarantees(function):
    if inspect.ismethod(function):
        function = function.__func__
    return (
        vars(function).get("__hug_ensure__", ()) if inspect.isfunction(function) else ()
    )


def postconditions(function, signature, fields, binding, converters):
    """Compile once. Each call snapshots just the explicitly reviewed inputs."""
    rules = guarantees(function)
    if not rules:
        return None
    if binding and (binding.kind == "page" or binding.streaming):
        raise ValueError("Use hug.ensure on a form action or non-streaming operation.")
    if "result" in signature.parameters:
        raise ValueError("Rename the input named result before using hug.ensure.")
    allowed = {
        name
        for name, kind, *_ in fields
        if "." not in name
        and kind not in ("file", "strings", "integers", "floats", "booleans", "records")
        and name not in converters
    }
    if any(not allowed.issuperset(names) for _, names in rules):
        raise ValueError(
            "Bind hug.ensure to result and public text, number or boolean inputs."
        )
    positional = {
        p.name: i
        for i, p in enumerate(signature.parameters.values())
        if p.kind == p.POSITIONAL_ONLY
    }

    def check(result, args, named):
        def read(key):
            if key in positional:
                return args[positional[key]]
            return named.get(key, signature.parameters[key].default)

        # Projection emits only builtin scalars, lists and dictionaries.
        guarantee(rules, result, read)
        return result

    return check
