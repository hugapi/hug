"""What each declaration means, written once. Expectations never vary by interface."""

from dataclasses import dataclass, field
from datetime import date

from adapters import Outcome

BIG = 2**70


def ok(value):
    return Outcome("ok", value)


def rejected(field=None, message=""):
    """No field means any correction will do, for example an unknown name."""
    return Outcome("rejected", field, message)


WITHHELD = Outcome("withheld")


@dataclass(frozen=True)
class Case:
    module: str
    function: str
    expect: Outcome
    inputs: dict | None = None
    # Typed words exercise spelling. Only command lines run these cases.
    argv: tuple[str, ...] | None = None
    # Values for a direct Python call, where they differ from their JSON form.
    values: dict | None = field(default=None, repr=False)

    @property
    def id(self):
        given = self.inputs if self.argv is None else list(self.argv)
        return f"{self.module}.{self.function} {given!r}"

    @property
    def python(self):
        return self.inputs if self.values is None else self.values


def cases(module, function, *rows):
    for given, expect, *values in rows:
        if isinstance(given, dict):
            yield Case(module, function, expect, given, None, *values)
        else:
            yield Case(module, function, expect, None, tuple(given.split(" ")))


CASES = [
    # Values and defaults.
    *cases(
        "plain",
        "scale",
        ({"count": 2}, ok(4)),
        ({"count": 2, "loud": True}, ok(6)),
        ({"count": 2, "loud": False}, ok(4)),
        ({"count": -3}, ok(-6)),
        ({"count": 0}, ok(0)),
        ({"count": BIG}, ok(2 * BIG)),
        ({}, rejected("count")),
        ({"count": 2, "other": 1}, rejected()),
    ),
    *cases(
        "plain",
        "echo",
        ({}, ok("1 False True")),
        ({"count": 2**63 - 1}, ok(f"{2**63 - 1} False True")),
        ({"count": -(2**63)}, ok(f"{-(2**63)} False True")),
        ({"count": BIG}, ok(f"{BIG} False True")),
        ({"loud": False, "quiet": False}, ok("1 False False")),
        ({"loud": True, "quiet": True}, ok("1 True True")),
    ),
    *cases("plain", "far", ({}, ok(str(BIG)))),
    # Integer spelling: an optional sign and ASCII digits, of any size.
    *cases(
        "plain",
        "echo",
        ("--count 2", ok("2 False True")),
        ("--count=+2", ok("2 False True")),
        ("--count=-2", ok("-2 False True")),
        ("--count -2", ok("-2 False True")),
        ("--count=007", ok("7 False True")),
        ("--count=-0", ok("0 False True")),
        (f"--count={BIG}", ok(f"{BIG} False True")),
        (f"--count=-{BIG}", ok(f"-{BIG} False True")),
        ("--count=" + "9" * 4300, ok("9" * 4300 + " False True")),
        ("--count=" + "9" * 4301, rejected("count")),
        ("--count=" + "0" * 4301, rejected("count")),
        ("--count=1_000", rejected("count")),
        ("--count=\N{ARABIC-INDIC DIGIT THREE}", rejected("count")),
        ("--count=\N{FULLWIDTH DIGIT TWO}", rejected("count")),
        ("--count=2.0", rejected("count")),
        ("--count=1e3", rejected("count")),
        ("--count=0x2", rejected("count")),
        ("--count=+-2", rejected("count")),
        ("--count=", rejected("count")),
        ("--count", rejected()),
        ("--count=1 --count=2", rejected()),
    ),
    Case("plain", "echo", rejected("count"), None, ("--count= 2",)),
    # Only ASCII digits make a negative number, so this is an unknown option.
    Case("plain", "greet", rejected(), None, ("--name", "-\N{ARABIC-INDIC DIGIT TWO}")),
    Case("plain", "greet", ok("Dear -2"), None, ("--name", "-2")),
    Case("plain", "echo", rejected("count"), None, ("--count", "2 ")),
    Case("plain", "echo", rejected("count"), None, ("--count", "2\n")),
    # Every optional switch can be turned off by name.
    *cases(
        "plain",
        "echo",
        ("--loud", ok("1 True True")),
        ("--no-loud", ok("1 False True")),
        ("--no-quiet", ok("1 False False")),
        ("--quiet", ok("1 False True")),
        ("--loud=true", rejected()),
        ("--loud --no-loud", rejected()),
        ("--no-count", rejected()),
        ("--no-other", rejected()),
        ("--LOUD", rejected()),
        ("extra", rejected()),
    ),
    *cases(
        "plain",
        "switches",
        ({}, ok("False True False")),
        ({"verbose": True, "force": True}, ok("True True True")),
        ("-v --skip-check --force", ok("True False True")),
        ("--verbose", ok("True True False")),
        ("--no-verbose", rejected()),
        ("--no-force", rejected()),
    ),
    *cases(
        "plain",
        "unlock",
        ({}, ok("True")),
        ("--secret", ok("True")),
        ("--no-secret", ok("False")),
    ),
    *cases(
        "plain",
        "workers",
        ({}, ok("1")),
        ({"jobs": 3}, ok("3")),
        ("--jobs", ok("-1")),
        ("-j", ok("-1")),
        ("--jobs=1_0", rejected("jobs")),
    ),
    *cases(
        "plain",
        "confirm",
        ("--sure=true", ok("True")),
        ("--sure=no", ok("False")),
        ("--sure", rejected("sure")),
        ("--no-sure", rejected()),
        ({}, rejected("sure")),
    ),
    # A required plain parameter can be given by position or by name.
    *cases(
        "plain",
        "scale",
        ("2 --loud", ok(6)),
        ("--count=2 --loud", ok(6)),
        ("2 3", rejected()),
    ),
    # Text is data, including text that looks like something else.
    *cases(
        "plain",
        "greet",
        ({"name": "Ada"}, ok("Dear Ada")),
        ({"name": ""}, ok("Dear ")),
        ({"name": "José ✓"}, ok("Dear José ✓")),
        ({"name": "--title"}, ok("Dear --title")),
        ({"name": "a=b"}, ok("Dear a=b")),
        ({"name": "Ada", "title": "Countess"}, ok("Countess Ada")),
        ({"title": "Countess"}, rejected("name")),
        ("--name Ada --title", rejected()),
    ),
    *cases(
        "plain",
        "pick",
        ({}, ok("safe")),
        ({"mode": "fast"}, ok("fast")),
        ({"mode": "slow"}, rejected("mode")),
        ({"mode": "Fast"}, rejected("mode")),
    ),
    *cases(
        "plain",
        "grade",
        ({}, ok("1")),
        ({"level": 2}, ok("2")),
        ({"level": 3}, rejected("level")),
        ("--level=+2", ok("2")),
    ),
    *cases(
        "plain",
        "weigh",
        ({"weight": 0.5}, ok("0.5")),
        ({"weight": -2}, ok("-2.0")),
        ({"weight": 2**53}, ok("9007199254740992.0")),
        ({"weight": BIG}, ok("1.1805916207174113e+21")),
        ({"weight": 2**53 + 1}, ok("9007199254740992.0")),
        ({"weight": BIG + 1}, ok("1.1805916207174113e+21")),
        ({"weight": 10**400}, rejected("weight")),
        ("--weight=+2", ok("2.0")),
        ("--weight=1e3", ok("1000.0")),
        ("--weight=9007199254740993", ok("9007199254740992.0")),
        ("--weight=0009007199254740992", ok("9007199254740992.0")),
        ("--weight=-Infinity", ok("-inf")),
        ("--weight=nan", rejected("weight")),
        ("--weight=1e400", rejected("weight")),
    ),
    *cases(
        "plain",
        "collect",
        ({"tag": ["b", "a", "b"]}, ok("b|a|b")),
        ({"tag": ["one"]}, ok("one")),
        ({}, rejected("tag")),
    ),
    # Rules are part of the function.
    *cases(
        "rules",
        "double",
        ({"count": 2}, ok(4)),
        ({"count": 13}, rejected("count", "Thirteen is reserved.")),
        ({"count": 500}, WITHHELD),
    ),
    *cases("rules", "sampled", ({"count": 2}, ok(4)), ({}, rejected("count"))),
    *cases(
        "rules",
        "bounded",
        ({"count": 1}, ok(1)),
        ({"count": 10}, ok(10)),
        ({"count": 0}, rejected("count", "at least 1 and at most 10")),
        ({"count": 11}, rejected("count", "at least 1 and at most 10")),
    ),
    *cases(
        "rules",
        "floor",
        ({"count": BIG}, ok(str(BIG))),
        ({"count": -BIG}, rejected("count")),
    ),
    *cases(
        "rules",
        "label",
        ({"text": "ab"}, ok("ab")),
        ({"text": "👋👋👋👋👋"}, ok("👋👋👋👋👋")),
        ({"text": "a"}, rejected("text", "at least 2 and at most 5 characters")),
        ({"text": "abcdef"}, rejected("text", "at least 2 and at most 5 characters")),
    ),
    *cases(
        "rules",
        "contact",
        ({"email": "a@example.org"}, ok("a@example.org")),
        ({"email": "nobody"}, rejected("email", "an email address")),
    ),
    *cases(
        "rules",
        "note",
        ({"text": " x "}, ok(" x ")),
        ({"text": "  "}, rejected("text", "more than whitespace")),
    ),
    *cases(
        "rules",
        "span",
        (
            {"start": "2027-01-01", "end": "2027-01-04"},
            ok(3),
            {"start": date(2027, 1, 1), "end": date(2027, 1, 4)},
        ),
        (
            {"start": "2027-01-04", "end": "2027-01-01"},
            rejected("end", "End on or after the start."),
            {"start": date(2027, 1, 4), "end": date(2027, 1, 1)},
        ),
        ({"start": "2027-02-30", "end": "2027-03-01"}, rejected("start")),
    ),
    *cases(
        "rules",
        "wrap",
        ({}, ok("False ")),
        ({"gift": True, "message": "Enjoy"}, ok("True Enjoy")),
        ({"gift": True}, rejected("message", "Write a gift message.")),
    ),
    *cases(
        "rules",
        "timer",
        ({"minutes": 5, "alarm": True}, ok("5 True")),
        ({"alarm": True}, rejected("alarm", "Set a duration first.")),
    ),
]

# A JSON or Python caller has types. A wrong one is a mistake, not a spelling.
TYPES = [
    *cases(
        "plain",
        "scale",
        ({"count": "2"}, rejected("count")),
        ({"count": "x"}, rejected("count")),
        ({"count": True}, rejected("count")),
        ({"count": 2.0}, rejected("count")),
        ({"count": 2.5}, rejected("count")),
        ({"count": None}, rejected("count")),
        ({"count": [2]}, rejected("count")),
        ({"count": 2, "loud": "false"}, rejected("loud")),
        ({"count": 2, "loud": 1}, rejected("loud")),
    ),
    *cases(
        "plain",
        "greet",
        ({"name": 3}, rejected("name")),
        ({"name": None}, rejected("name")),
        ({"name": "Ada", "title": None}, ok("Dear Ada")),
    ),
    *cases("plain", "grade", ({"level": "2"}, rejected("level"))),
    *cases(
        "plain",
        "collect",
        ({"tag": "one"}, rejected("tag")),
        ({"tag": ["a", 1]}, rejected("tag")),
        ({"tag": []}, ok("")),
    ),
]

# Results every interface should present without failing or printing internals.
OUTPUTS = ("chores", "page", "summary", "board", "panel")

# What a description must say about each input: type, required, default, limits.
DESCRIPTIONS = {
    ("plain", "scale"): {
        "count": {"type": "integer", "required": True},
        "loud": {"type": "boolean", "default": False},
    },
    ("plain", "echo"): {
        "count": {"type": "integer", "default": 1},
        "loud": {"type": "boolean", "default": False},
        "quiet": {"type": "boolean", "default": True},
    },
    ("plain", "pick"): {
        "mode": {"type": "string", "default": "safe", "choices": ["safe", "fast"]},
    },
    ("plain", "grade"): {
        "level": {"type": "integer", "default": 1, "choices": [1, 2]},
    },
    ("rules", "bounded"): {
        "count": {"type": "integer", "required": True, "limits": {"ge": 1, "le": 10}},
    },
    ("rules", "label"): {
        "text": {"type": "string", "required": True, "limits": {"min": 2, "max": 5}},
    },
}
