"""Offline readability rule explanations for editors and review extensions."""

__all__ = ["explain"]

_RULES = {
    "HFR001": (
        "A conditional expression can hide a write.",
        "Separate the guard and the effect.",
    ),
    "HFR002": (
        "A policy decision is compressed into a result.",
        "Name the policy and show the denial path.",
    ),
    "HFR003": (
        "Another function repeats this rejecting guard.",
        "Check whether one domain rule should own both checks.",
    ),
    "HFR004": (
        "Returning a whole record or sensitive key may disclose private data.",
        "Project only fields the caller may read.",
    ),
    "HFR005": (
        "A generic verb obscures the operation.",
        "Name the domain action and units.",
    ),
    "HFR006": (
        "A mutable default shares state across calls.",
        "Use None and allocate per call unless sharing is intentional.",
    ),
    "HFR007": (
        "Three nested decisions obscure the successful path.",
        "Consider a guard clause.",
    ),
    "HFR008": (
        "This function only forwards its arguments.",
        "Inline it or explain the adapter boundary.",
    ),
    "HFR009": (
        "Nested calls or a long or cyclic provider chain can hide dependencies.",
        "Name intermediate values where policy or failure changes.",
    ),
    "HFR010": (
        "Source could not be parsed.",
        "Repair the syntax or check the Python version.",
    ),
    "HFR011": (
        "Hug prints returned command values. Printing the same value can duplicate output.",
        "Return the result once and test the exact CLI output.",
    ),
}


def explain(rule: str) -> dict[str, str]:
    """Look up a stable rule ID. Returned text never comes from project files."""
    if not isinstance(rule, str) or rule not in _RULES:
        raise ValueError("Unknown readability rule")
    why, fix = _RULES[rule]
    return {"why": why, "fix": fix}
