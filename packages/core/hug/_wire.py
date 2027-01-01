"""Check what came over the wire, and name everything that is wrong at once.

HTTP and MCP share this. The codes and the words are part of both contracts.
"""

from ._check import _reader

ITEMS = 128  # The most values that one list may have.
# For each kind: the code, and what is asked for.
KINDS = {
    "str": ("invalid_text", "text"),
    "int": ("invalid_integer", "an integer"),
    "float": ("invalid_float", "a number"),
    "bool": ("invalid_boolean", "true or false"),
    "path": ("invalid_text", "text"),
    "date": ("invalid_date", "a date such as 2026-12-31"),
    "time": ("invalid_time", "a local time such as 14:30"),
    "datetime": ("invalid_text", "text"),
}
LOCAL = ("invalid_datetime", "a local date and time such as 2026-12-31T14:30")
MOMENT = "Expected an ISO date and time with optional UTC offset."
_SPELLED = ("path", "date", "time", "datetime")


def issue_of(source, field, code, message):
    return {"source": source, "field": field, "code": code, "message": message}


def groups(inputs):
    """The names of the records among the inputs, each before those inside it."""
    found = {}
    for name in inputs:
        for at, letter in enumerate(name):
            if letter == ".":
                found[name[:at]] = True
    return found


def flatten(inputs, values, source="body", *, strict=False):
    """Give the fields of each record their whole name. An object is always needed.

    Without one, nothing else about the values is known to be right, so only that
    is reported.
    """
    missing, flat, errors = groups(inputs), {}, []

    def keys(data):
        if strict and any(type(key) is not str or "." in key for key in data):
            raise ValueError("Use nested objects for records.")
        return sorted(data)

    pending = [(k, values[k]) for k in keys(values)]
    while pending:
        name, value = pending.pop()
        if name not in missing:
            flat[name] = value
            continue
        del missing[name]
        if type(value) is dict:
            pending += ((f"{name}.{key}", value[key]) for key in keys(value))
        else:
            errors.append(
                issue_of(source, name, "invalid_record", "Expected an object.")
            )
    errors += (
        issue_of(source, name, "required", "Missing required object.")
        for name in sorted(missing)
    )
    return flat, errors


def examine(prepared, inputs, values, text, places):
    """Return the inputs that are right, and an issue for each other one.

    text names the values that arrived as words, as in a query. The others are
    decoded JSON. places says where each value stood, or should have.
    """
    errors = [
        issue_of(places[name], name, "unexpected", "Unexpected argument.")
        for name in sorted(values)
        if name not in inputs
    ]
    # Dates have one spelling on the wire, also in a query.
    words = {
        name: values[name]
        for name in text
        if inputs.get(name, {}).get("kind") not in _SPELLED
    }
    data = {name: value for name, value in values.items() if name not in words}
    checked, problems = prepared.examine(words, "text")
    right, wrong = prepared.examine(data, "json")
    checked |= right
    problems |= wrong
    late = []
    for name, item in inputs.items():
        place = places[name]
        if name not in values:
            if item["required"]:
                errors.append(issue_of(place, name, "required", f"{name} is required."))
            continue
        given = values[name]
        moment = item["kind"] == "datetime" and not item.get("local")
        if moment and name in problems and type(given) is str:
            # It is text, so it is read after everything else.
            late.append(issue_of(place, name, "input_error", MOMENT))
            continue
        code = _code(item, given, checked.get(name), name in problems)
        if code:
            words = _sentence(item, code, problems.get(name, ""))
            errors.append(issue_of(place, name, code, f"{name} {words}"))
    return checked, errors or late


def _asks(item):
    return LOCAL if item.get("local") else KINDS[item["kind"]]


def _code(item, given, value, wrong):
    kind = _asks(item)[0]
    if item.get("many") and given is not None:
        long = type(given) is not list or len(given) > ITEMS
        if item["kind"] == "str" and (long or wrong):
            return "invalid_string_list"
        if long:
            return "invalid_list"
    if not wrong:
        # The wire has 64 bits for an integer, as the description says.
        numbers = value if type(value) is list else [value]
        wide = any(type(n) is int and not -(2**63) <= n < 2**63 for n in numbers)
        return kind if wide and item["kind"] == "int" else None
    if item.get("many"):
        if given is None:
            return "invalid_string_list" if item["kind"] == "str" else "invalid_list"
        return kind
    if item.get("choices"):
        return "invalid_choice"
    if item.get("requirement") and _fits(item, given):
        formats = {"email": "invalid_email", "nonempty": "empty"}
        return formats.get(item.get("format"), "outside_bounds")
    return kind


def _fits(item, value):
    """Whether the type is right, so that only the rule can be wrong."""
    plain = {"kind": item["kind"], "nullable": item.get("nullable")}
    sources = ("json", "text") if type(value) is str else ("json",)
    return any(_reader(plain, source)(value)[1] is None for source in sources)


def _sentence(item, code, problem):
    """The words after the name of the input."""
    if code == "invalid_list":
        return f"must be a list of up to {ITEMS} values."
    if code == "invalid_string_list":
        return f"must be a list of up to {ITEMS} strings."
    if code == "invalid_choice":
        return f"must be one of {', '.join(map(str, item['choices']))}."
    wrong, wanted = _asks(item)
    if code == wrong:
        return f"must be {wanted}."
    return problem[0].lower() + problem[1:]
