"""Every place an interface departs from the shared expectation, and why.

DELIBERATE differences follow from the medium and stay. INTERFACES names the
stage of SHARED_CORE_GOAL.md that removes them. OPEN ones belong to the larger
command, HTTP and MCP hosts of hug-dev, and no stage removes them yet. The runner
fails when a listed
difference stops happening, so fixing one means deleting it here.

The shared core and hug.Command on top of it have no entry. What is listed
belongs to the other interfaces of full Hug and to the older small packages.
"""

from dataclasses import dataclass

from adapters import Outcome
from cases import BIG, ok, rejected

DELIBERATE = "deliberate"
OPEN = "open"
INTERFACES = "stage 3"
REFUSED = Outcome("refused")


@dataclass(frozen=True, eq=False)
class Difference:
    interfaces: tuple[str, ...]
    module: str
    functions: tuple[str, ...]
    observed: Outcome
    status: str
    reason: str
    # None covers every case of these functions.
    given: tuple | None = None

    def covers(self, interface, case):
        return (
            interface in self.interfaces
            and case.module == self.module
            and case.function in self.functions
            and (
                self.given is None
                # repr keeps 1, True and 1.0 apart.
                or repr(case.inputs if case.argv is None else case.argv)
                in map(repr, self.given)
            )
        )


SMALL = ("hug-http", "hug-mcp")
POLICIES = ("double", "sampled", "span", "wrap", "timer")
LIMITS = ("bounded", "floor", "label", "contact", "note")


def returned(field, message=""):
    return Outcome("returned_errors", field, message)


DIFFERENCES = [
    Difference(
        SMALL,
        "rules",
        (*POLICIES, *LIMITS),
        REFUSED,
        INTERFACES,
        "The small JSON packages bind plain str, bool and int parameters only.",
    ),
    Difference(
        SMALL,
        "plain",
        ("greet", "pick", "grade", "collect", "switches", "workers"),
        REFUSED,
        INTERFACES,
        "The small JSON packages bind plain str, bool and int parameters only.",
    ),
    Difference(
        ("http", "mcp"),
        "plain",
        ("grade",),
        REFUSED,
        INTERFACES,
        "HTTP and MCP accept text choices but not integer choices.",
    ),
    Difference(
        ("cli",),
        "plain",
        ("scale",),
        rejected(),
        OPEN,
        "hug.CLI takes a plain required parameter by position, never by name.",
        (("--count=2", "--loud"),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("confirm",),
        rejected(None, "Option '--sure' requires an argument"),
        OPEN,
        "hug.CLI names the option in this message without a field code.",
        (("--sure",),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("workers",),
        REFUSED,
        OPEN,
        "The native parser has no implicit values, so groups refuse them.",
    ),
    Difference(
        ("cli",),
        "plain",
        ("greet",),
        ok("Dear -\N{ARABIC-INDIC DIGIT TWO}"),
        OPEN,
        "hug.CLI sees an option only in a dash and an ASCII letter. hug.Command "
        "sees one in any dashed word that is not a number.",
        (("--name", "-\N{ARABIC-INDIC DIGIT TWO}"),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("unlock",),
        rejected(None, "No such option: --no-secret"),
        OPEN,
        "hug.CLI adds no negative beside names=, even to a switch that starts on.",
        (("--no-secret",),),
    ),
    Difference(
        ("http", "http-alone", "mcp", "mcp-alone", *SMALL),
        "plain",
        ("unlock",),
        REFUSED,
        DELIBERATE,
        "HTTP and MCP refuse a secret as an ordinary input.",
    ),
    # Integers.
    Difference(
        ("http", "http-alone", "mcp", "mcp-alone"),
        "plain",
        ("echo", "scale"),
        rejected("count"),
        DELIBERATE,
        "HTTP publishes int64, and MCP uses the same wire range.",
        ({"count": BIG},),
    ),
    Difference(
        ("http", "http-alone", "mcp", "mcp-alone"),
        "rules",
        ("floor",),
        rejected("count"),
        DELIBERATE,
        "HTTP publishes int64, and MCP uses the same wire range.",
        ({"count": BIG},),
    ),
    Difference(
        ("http", "http-alone"),
        "plain",
        ("weigh",),
        rejected("", "JSON number is outside the supported range."),
        DELIBERATE,
        "The JSON decoder refuses the whole body before any field is known.",
        ({"weight": 10**400},),
    ),
    Difference(
        ("cli",),
        "plain",
        ("scale",),
        Outcome("failed", None, "expected a signed 64-bit integer"),
        OPEN,
        "hug.CLI limits a result to int64, and says so after the function ran.",
        ({"count": BIG},),
    ),
    Difference(
        ("cli",),
        "plain",
        ("far",),
        rejected(None, "use a signed 64-bit integer default"),
        OPEN,
        "hug.CLI cannot plan a default beyond int64, and says so when called.",
    ),
    Difference(
        ("http", "mcp"),
        "plain",
        ("far",),
        REFUSED,
        OPEN,
        "A default beyond int64 is refused at startup, with the name of the input.",
    ),
    Difference(
        ("cli",),
        "plain",
        ("grade",),
        rejected("level"),
        OPEN,
        "hug.CLI matches the spelling of a numeric choice, not its value.",
        (("--level=+2",),),
    ),
    # Wording. The same rule should read the same everywhere.
    Difference(
        ("cli", "mcp", "mcp-alone"),
        "rules",
        ("bounded",),
        rejected("count", "greater than or equal to 1"),
        OPEN,
        "The message names the broken side only, where HTTP states both limits.",
        ({"count": 0},),
    ),
    Difference(
        ("cli", "mcp", "mcp-alone"),
        "rules",
        ("bounded",),
        rejected("count", "less than or equal to 10"),
        OPEN,
        "The message names the broken side only, where HTTP states both limits.",
        ({"count": 11},),
    ),
    # MCP.
    *(
        Difference(
            (
                "mcp",
                "mcp-alone",
            ),
            "rules",
            (function,),
            Outcome("unnamed", None, message),
            OPEN,
            "MCP passes on the message of a rule but not the field it corrects.",
            (inputs,),
        )
        for function, inputs, message in (
            ("double", {"count": 13}, "Thirteen is reserved."),
            (
                "span",
                {"start": "2027-01-04", "end": "2027-01-01"},
                "End on or after the start.",
            ),
            ("wrap", {"gift": True}, "Write a gift message."),
            ("timer", {"alarm": True}, "Set a duration first."),
        )
    ),
    Difference(
        ("mcp",),
        "rules",
        ("double",),
        Outcome("failed"),
        OPEN,
        "MCP withholds the result but reports it like any other failure.",
        ({"count": 500},),
    ),
    *(
        Difference(
            (
                "mcp",
                "mcp-alone",
            ),
            "plain",
            ("scale",),
            ok(value),
            INTERFACES,
            "The MCP host converts loosely typed arguments unless "
            "strict_input_validation is on. HTTP rejects them.",
            (inputs,),
        )
        for inputs, value in (
            ({"count": "2"}, 4),
            ({"count": True}, 2),
            ({"count": 2.0}, 4),
            ({"count": 2, "loud": "false"}, 4),
            ({"count": 2, "loud": 1}, 6),
        )
    ),
    # hug.managed.
    *(
        Difference(
            ("managed",),
            module,
            (function,),
            returned(field),
            DELIBERATE,
            "hug.managed returns {'errors': ...} for a bad input instead of raising.",
            given,
        )
        for module, function, field, given in (
            (
                "plain",
                "scale",
                "count",
                ({}, *({"count": v} for v in ("x", None, [2]))),
            ),
            ("plain", "greet", "name", ({"title": "Countess"},)),
            ("plain", "pick", "mode", ({"mode": "slow"}, {"mode": "Fast"})),
            ("plain", "grade", "level", ({"level": 3}, {"level": "2"})),
            ("plain", "collect", "tag", ({}, {"tag": "one"})),
            (
                "plain",
                "weigh",
                "weight",
                ({"weight": 10**400},),
            ),
            ("plain", "confirm", "sure", ({},)),
            ("rules", "sampled", "count", ({},)),
            ("rules", "bounded", "count", ({"count": 0}, {"count": 11})),
            ("rules", "floor", "count", ({"count": -BIG},)),
            ("rules", "label", "text", ({"text": "a"}, {"text": "abcdef"})),
            ("rules", "span", "start", ({"start": "2027-02-30", "end": "2027-03-01"},)),
            ("rules", "contact", "email", ({"email": "nobody"},)),
            ("rules", "note", "text", ({"text": "  "},)),
        )
    ),
    *(
        Difference(
            ("managed",),
            "plain",
            (function,),
            ok(value),
            DELIBERATE,
            "hug.managed converts a value of another type, as Hug 2 did.",
            (inputs,),
        )
        for function, inputs, value in (
            ("scale", {"count": "2"}, 4),
            ("scale", {"count": True}, 2),
            ("scale", {"count": 2.0}, 4),
            ("scale", {"count": 2.5}, 4),
            ("scale", {"count": 2, "loud": "false"}, 6),
            ("scale", {"count": 2, "loud": 1}, 6),
            ("greet", {"name": 3}, "Dear 3"),
            ("greet", {"name": None}, "Dear None"),
            ("collect", {"tag": ["a", 1]}, "a|1"),
        )
    ),
]

# What each interface makes of a result with a meaning. "structure" means it
# printed the internal tree. "failed" means the caller got an error after the
# function had run. Local calls return the object itself and stay out of this.
PRESENTED = {
    "chores": {"cli": "presented", "http": "presented", "mcp": "presented"},
    "page": {"cli": "presented", "http": "presented", "mcp": "presented"},
    "summary": {"cli": "structure", "http": "structure", "mcp": "structure"},
    "board": {"cli": "failed", "http": "failed", "mcp": "failed"},
    "panel": {"cli": "failed", "http": "failed", "mcp": "failed"},
}

# Descriptions that leave out part of what the function says, still open.
# The static reader reports an integer choice as text without its choices.
DESCRIBED = {("static", "grade"): {"level": {"type": "string", "default": 1}}}

# The public text of each rule and the interfaces that mention it. Only the
# shared core does. Elsewhere a caller learns about a rule by breaking it.
RULES = {
    "double": "Thirteen is reserved.",
    "span": "End on or after the start.",
    "wrap": "Write a gift message.",
    "timer": "Set a duration first.",
}
RULE_TEXT = dict.fromkeys(RULES, ("core",))
