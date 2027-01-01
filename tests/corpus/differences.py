"""Every place an interface departs from the shared expectation, and why.

DELIBERATE differences follow from the medium and stay. The others name the
stage of SHARED_CORE_GOAL.md that removes them. The runner fails when a listed
difference stops happening, so fixing one means deleting it here.
"""

from dataclasses import dataclass

from adapters import Outcome
from cases import BIG, ok, rejected

DELIBERATE = "deliberate"
CORE = "stage 1"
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


COMMANDS = ("command", "hug-cli")
SMALL = ("hug-http", "hug-mcp")
POLICIES = ("double", "sampled", "span", "wrap", "timer")
LIMITS = ("bounded", "floor", "label", "contact", "note")


def returned(field, message=""):
    return Outcome("returned_errors", field, message)


DIFFERENCES = [
    # A whole function the interface will not accept. Refusing is the safe
    # answer while an interface cannot enforce what the function declares.
    Difference(
        COMMANDS,
        "rules",
        (*POLICIES, *LIMITS),
        REFUSED,
        CORE,
        "hug.Command and hug-cli cannot enforce rules or carry examples.",
    ),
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
    # Command spelling. One parser cannot keep both, so Stage 1 has to choose.
    Difference(
        COMMANDS,
        "plain",
        ("scale",),
        rejected("count"),
        CORE,
        "hug.Command takes a plain required parameter by name, never by position.",
        (("2", "--loud"),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("scale",),
        rejected(),
        CORE,
        "hug.CLI takes a plain required parameter by position, never by name.",
        (("--count=2", "--loud"),),
    ),
    Difference(
        COMMANDS,
        "plain",
        ("confirm",),
        rejected("sure"),
        CORE,
        "hug.Command cannot pass False to a required switch.",
        (("--sure=true",), ("--sure=no",)),
    ),
    Difference(
        COMMANDS,
        "plain",
        ("confirm",),
        ok("True"),
        CORE,
        "hug.Command reads a bare required switch as True. hug.CLI wants a value.",
        (("--sure",),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("confirm",),
        rejected(None, "Option '--sure' requires an argument"),
        CORE,
        "hug.CLI names the option in this message without a field code.",
        (("--sure",),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("workers",),
        REFUSED,
        CORE,
        "The native parser has no implicit values, so groups refuse them.",
    ),
    Difference(
        ("cli",),
        "plain",
        ("greet",),
        ok("Dear -\N{ARABIC-INDIC DIGIT TWO}"),
        CORE,
        "hug.CLI sees an option only in a dash and an ASCII letter. hug.Command "
        "sees one in any dashed word that is not a number.",
        (("--name", "-\N{ARABIC-INDIC DIGIT TWO}"),),
    ),
    Difference(
        ("cli",),
        "plain",
        ("unlock",),
        rejected(None, "No such option: --no-secret"),
        CORE,
        "hug.CLI adds no negative beside names=, even to a switch that starts on.",
        (("--no-secret",),),
    ),
    Difference(
        ("http", "mcp", *SMALL),
        "plain",
        ("unlock",),
        REFUSED,
        DELIBERATE,
        "HTTP and MCP refuse a secret as an ordinary input.",
    ),
    # Integers.
    Difference(
        ("http", "mcp"),
        "plain",
        ("echo", "scale"),
        rejected("count"),
        DELIBERATE,
        "HTTP publishes int64, and MCP uses the same wire range.",
        ({"count": BIG},),
    ),
    Difference(
        ("http", "mcp"),
        "rules",
        ("floor",),
        rejected("count"),
        DELIBERATE,
        "HTTP publishes int64, and MCP uses the same wire range.",
        ({"count": BIG},),
    ),
    Difference(
        ("cli",),
        "plain",
        ("scale",),
        Outcome("failed", None, "expected a signed 64-bit integer"),
        CORE,
        "hug.CLI limits a result to int64, and says so after the function ran.",
        ({"count": BIG},),
    ),
    Difference(
        ("cli",),
        "plain",
        ("far",),
        Outcome("failed", None, "too large"),
        CORE,
        "hug.CLI cannot plan a default beyond int64.",
    ),
    Difference(
        ("http", "mcp"),
        "plain",
        ("far",),
        REFUSED,
        CORE,
        "A default beyond int64 stops startup with a bare OverflowError.",
    ),
    Difference(
        ("cli",),
        "plain",
        ("grade",),
        rejected("level"),
        CORE,
        "hug.CLI matches the spelling of a numeric choice, not its value.",
        (("--level=+2",),),
    ),
    # Wording. The same rule should read the same everywhere.
    Difference(
        ("cli", "mcp"),
        "rules",
        ("bounded",),
        rejected("count", "greater than or equal to 1"),
        CORE,
        "The message names the broken side only, where HTTP states both limits.",
        ({"count": 0},),
    ),
    Difference(
        ("cli", "mcp"),
        "rules",
        ("bounded",),
        rejected("count", "less than or equal to 10"),
        CORE,
        "The message names the broken side only, where HTTP states both limits.",
        ({"count": 11},),
    ),
    # MCP.
    *(
        Difference(
            ("mcp",),
            "rules",
            (function,),
            Outcome("unnamed", None, message),
            CORE,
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
        CORE,
        "MCP withholds the result but reports it like any other failure.",
        ({"count": 500},),
    ),
    *(
        Difference(
            ("mcp",),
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
    # hug.local.
    *(
        Difference(
            ("local",),
            module,
            (function,),
            returned(field),
            CORE,
            "hug.local returns {'errors': ...} for a bad input instead of raising.",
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
            ("plain", "confirm", "sure", ({},)),
            ("rules", "sampled", "count", ({},)),
            ("rules", "bounded", "count", ({"count": 0}, {"count": 11})),
            ("rules", "floor", "count", ({"count": -BIG},)),
            ("rules", "label", "text", ({"text": "a"}, {"text": "abcdef"})),
            ("rules", "span", "start", ({"start": "2027-02-30", "end": "2027-03-01"},)),
        )
    ),
    *(
        Difference(
            ("local",),
            "plain",
            (function,),
            ok(value),
            CORE,
            "hug.local converts a value of the wrong type. It should refuse.",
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
    *(
        Difference(
            ("local",),
            "rules",
            (function,),
            ok(value),
            CORE,
            "hug.local skips the ready-made Email and NonEmpty rules.",
            ({name: value},),
        )
        for function, name, value in (
            ("contact", "email", "nobody"),
            ("note", "text", "  "),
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

# Descriptions that leave out part of what the function says, all for stage 1.
# The static reader reports an integer choice as text without its choices.
DESCRIBED = {("static", "grade"): {"level": {"type": "string", "default": 1}}}

# The public text of each rule and the interfaces that mention it. Today none
# does. A caller learns about a rule only by breaking it.
RULES = {
    "double": "Thirteen is reserved.",
    "span": "End on or after the start.",
    "wrap": "Write a gift message.",
    "timer": "Set a duration first.",
}
RULE_TEXT: dict[str, tuple[str, ...]] = {}
