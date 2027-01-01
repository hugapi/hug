"""What MCP answers, recorded once. hug-dev and hug-mcp alone must both agree.

`python mcp_contract.py` writes mcp_answers.json again with the installed
implementation. Do that with hug-dev, and only for a change that is meant.
"""

import asyncio
import io
import json
import sys
from contextlib import redirect_stderr
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Annotated, Any, Literal

import hug

ANSWERS = Path(__file__).with_name("mcp_answers.json")
app = hug.MCP("shop", instructions="Be kind.", version="3")


class Kind(hug.MCP.Error):
    """An error of the application that only happens to be public."""


@dataclass
class Item:
    sku: str
    count: int
    _revision: int = 1


@dataclass
class Day:
    on: date
    item: Item | None = None


@dataclass
class Part:
    sku: Annotated[str, hug.Length(min=1, max=5)]
    count: Annotated[int, hug.Range(ge=1)] = 1


@dataclass
class Extra:
    on: bool = True
    day: date | None = None


@hug.require(lambda low, high: low <= high, field="high", message="Not below low.")
@dataclass(frozen=True)
class Parcel:
    """One thing to send."""

    part: Part
    low: int
    when: datetime
    high: int = 5
    extra: Extra = field(default_factory=Extra)
    tags: list[str] = field(default_factory=list)
    kind: Literal["a", "b"] = "a"
    note: str | None = None
    ratio: float = 1.0
    _rate: int = 3
    sent: int = field(default=9, init=False)


@app.tool()
@hug.require(lambda n: n > 0, field="n", message="Send one or more.")
def parcels(it: Parcel, n: int = 1) -> str:
    """Send several."""
    if n == 7:
        raise hug.InputError("it.extra.on", "Not on a seventh.")
    if n == 8:
        raise hug.InputError("it.extra", "Not an input.")
    return repr((it, n))


@app.tool()
def extra(extra: Extra) -> Extra:
    return extra


@app.tool()
def add(a: int, b: int = 2) -> int:
    """Add two numbers.

    More about it.
    """
    return a + b


@app.tool(
    name="other-name", title="T", description="D", annotations={"readOnlyHint": True}
)
def more(
    tag: list[str],
    day: date = date(2027, 1, 2),
    mode: Literal["a", "b"] = "a",
    loud: bool = False,
    ratio: float = 1.0,
    note: str | None = None,
    size: Annotated[int, hug.Range(ge=1, le=5)] = 1,
    short: Annotated[str, hug.Length(max=3)] = "a",
) -> str:
    return repr((tag, day, mode, loud, ratio, note, size, short))


@app.tool()
@hug.require(lambda a, b: a < b, field="b", message="Use a larger b.")
@hug.ensure(lambda result: result < 10)
def rule(a: int, b: int) -> int:
    return a + b


def kind(name, hint, *values):
    """One tool with one input, called with each value."""

    def give(x):
        return repr(x)

    give.__annotations__ |= {"x": hint, "return": str}
    give.__name__ = give.__qualname__ = f"takes_{name}"
    app.tool()(give)
    return [(give.__name__, {"x": value}) for value in values]


def result(name, hint, value):
    def give():
        if isinstance(value, BaseException):
            raise value
        return value

    give.__annotations__["return"] = hint
    give.__name__ = give.__qualname__ = f"gives_{name}"
    app.tool()(give)
    return [(give.__name__, {})]


LARGE = 2**63
WHEN = "2027-01-02T03:04"
GOOD = {"part": {"sku": "tea"}, "low": 1, "when": WHEN, "extra": {}}
PARCELS = [
    GOOD,
    GOOD | {"when": "x"},
    GOOD | {"when": "x", "low": "a"},
    GOOD | {"when": 1},
    GOOD | {"low": 9},
    GOOD | {"low": 9, "high": 9, "tags": ["q"], "kind": "b", "ratio": 2, "note": "n"},
    GOOD | {"note": None, "high": None, "kind": "c", "tags": [1], "ratio": "x"},
    GOOD | {"extra": {"on": False, "day": "2027-01-02"}},
    GOOD | {"extra": {"on": "yes", "day": "x", "more": 1}},
    GOOD | {"extra": None},
    GOOD | {"extra": [], "part": 3, "low": "a", "zz": 1},
    GOOD | {"part": {"sku": "", "count": 0}},
    GOOD | {"part": {}, "zz": {"a": 1}, "_rate": 1, "sent": 2},
    GOOD | {"part.sku": "a"},
    GOOD | {"low": 2**63},
    {"part": {"sku": "tea"}, "low": 1},
    {},
]


CALLS = [
    *(("parcels", {"it": it}) for it in PARCELS),
    *(("parcels", {"it": GOOD, "n": n}) for n in (0, 2, "3", 7, 8, "a")),
    *(("parcels", given) for given in ({}, {"n": 1}, {"it": 1}, {"it": "{}"}, GOOD)),
    ("parcels", {"it": 1, "n": "a"}),
    ("parcels", {"it": GOOD | {"low": 9}, "n": 0}),
    ("parcels", {"it": GOOD | {"low": "1"}}),
    ("parcels", {"it": GOOD | {"low": 1.0}}),
    ("parcels", {"it": GOOD, "x.y": 1}),
    ("parcels", {"it": GOOD, "x": {"y.z": 1}, "n": "a"}),
    ("rule", {"a": 1, "b.c": 2}),
    ("extra", {"extra": {}}),
    ("extra", {"extra": {"on": "no"}}),
    ("extra", {"extra": {"on": False, "day": "2027-01-02"}}),
    *(("add", given) for given in ({"a": 1}, {"a": 1, "b": 3}, {}, None)),
    *(("add", {"a": a}) for a in ("x", "2", True, 2.0, 2.5, None, LARGE)),
    ("add", {"a": 1, "z": 1}),
    ("add", {"a": 1, "z": 1, "y": 2}),
    ("add", {"a": "x", "b": "y", "z": 1}),
    ("add", {"b": None}),
    ("nope", {}),
    ("other-name", {}),
    *(
        ("other-name", {"tag": ["a"]} | given)
        for given in (
            {},
            {"tag": "a"},
            {"tag": [1]},
            {"day": "2027-02-30"},
            {"day": "2027-02-03", "mode": "b", "loud": "yes", "ratio": 2, "note": None},
            {"mode": "c"},
            {"size": 9},
            {"size": 0},
            {"size": "9"},
            {"short": "abcd"},
            {"note": 5},
        )
    ),
    ("rule", {"a": 1, "b": 2}),
    ("rule", {"a": 2, "b": 1}),
    ("rule", {"a": 2, "b": 30}),
    *kind("int", int, *["2", " 2 ", "1_0", "2.0", "+5", "", "0x1", "٣", "1e2", "-3"]),
    *kind("whole", int, 1.0, 1.5, True, None, [], {}, LARGE, str(LARGE), -3),
    *kind(
        "float", float, *["2", " 2", "1e3", "nan", "inf", "", "x", "1_0"], 1, True, None
    ),
    *kind(
        "bool",
        bool,
        *["yes", "no", "on", "1", "t", "TRUE", " true", "", "2"],
        1,
        0,
        2,
        1.0,
        None,
    ),
    *kind("str", str, 1, None, True, ""),
    *kind("maybe", int | None, "2", None, "x", "null"),
    *kind("ints", list[int], ["1", 2], "1", [1.5], [], None, [1] * 129),
    *kind("strs", list[str], [], ["a"], [1], None, ["a"] * 129),
    *kind("date", date, "2027-01-02", "2027-1-2", 5, "x", None),
    *kind("moment", datetime, "2027-01-02T03:04", "2027-01-02T03:04:05Z", "x", 1),
    *kind("time", time, "03:04", "24:00", "x", "03:04:05"),
    *kind("one", Literal["a"], "a", "b", 1),
    *kind("open", Annotated[int, hug.Range(gt=1, lt=5)], 1, 5, 2, "9"),
    *kind("half", Annotated[float, hug.Range(ge=1.5)], 1, 2, "1"),
    *kind("email", Annotated[str, hug.Email()], "x", "a@b.co"),
    *kind("filled", Annotated[str, hug.NonEmpty()], " ", "a"),
    *result("record", Item, Item("a", 1)),
    *result("records", list[Item], [Item("a", 1)]),
    *result("day", Day, Day(date(2027, 1, 2))),
    *result("no_day", Day | None, None),
    *result("some_day", Day | None, Day(date(2027, 1, 2), Item("a", 1))),
    *result("nothing", None, None),
    *result("no_text", str | None, None),
    *result("text", str, "\u00e9"),
    *result("whole", float, 3),
    *result("date", date, date(2027, 1, 2)),
    *result("moment", datetime, datetime(2027, 1, 2, 3)),
    *result("time", time, time(3)),
    *result("names", dict[str, int], {"z": 1, "a": 2, "_b": 3}),
    *result("dates", dict[str, date], {"a": date(2027, 1, 2)}),
    *result("pair", tuple[int, str], (1, "a")),
    *result("either", int | str, "q"),
    *result("choice", Literal["a"], "a"),
    *result("switch", bool, True),
    *result("set", set[int], {1}),
    *result("any_number", Any, 5),
    *result("any_list", Any, [1]),
    *result("any_text", Any, "x"),
    *result("any_none", Any, None),
    *result("any_names", Any, {"a": 1, "_b": 2}),
    *result("plain_dict", dict, {"a": 1}),
    *result("plain_list", list, [1]),
    *result("wrong", int, "x"),
    *result("large", int, 2**70),
    *result("error", str, RuntimeError("private")),
    *result("refusal", str, PermissionError("private")),
    *result("busy", str, hug.Busy()),
    *result("public", str, hug.MCP.Error("Public.")),
    *result("public_lines", str, hug.MCP.Error("One.\nprivate")),
    *result("public_more", str, hug.MCP.Error("One.", "private")),
    *result("public_empty", str, hug.MCP.Error()),
    *result("public_kind", str, Kind("private")),
    *result("busy_reason", str, hug.Busy("private")),
    *result("too_late", str, hug.MCP.InvalidArguments("private")),
    *result("time_aware", time, time(3, tzinfo=UTC)),
    *result("any_local", Any, datetime(2027, 1, 2, 3)),
    *result("any_aware", Any, datetime(2027, 1, 2, 3, tzinfo=UTC)),
    *result("any_date", Any, date(2027, 1, 2)),
    *result("true", Literal[True], True),
    *result("plain_set", set, {1}),
    *kind("text", str, "\ud800", "a\udc00b"),
    *kind("texts", list[str], ["\ud800"]),
    *result("unknown_field", str, hug.InputError("zz", "Bad.")),
]


def public(tool):
    """A tool as any client reads it, without what has no value."""
    names = ("name", "title", "description", "inputSchema", "outputSchema")
    found = {name: getattr(tool, name) for name in names}
    notes = tool.annotations
    if notes is not None and not isinstance(notes, dict):
        notes = notes.model_dump(exclude_none=True)
    return {k: v for k, v in (found | {"annotations": notes}).items() if v is not None}


async def record():
    calls = []
    async with hug.MCPClient(app) as client:
        tools = [public(tool) for tool in await client.list_tools()]
        for name, given in CALLS:
            with redirect_stderr(io.StringIO()):
                got = await client.call_tool(name, given, raise_on_error=False)
            text = [part.text for part in got.content]
            reply = [got.is_error, text, got.structured_content, got.meta]
            calls.append([name, given, reply, repr(got.data)])
    return {"tools": tools, "calls": calls}


if __name__ == "__main__":
    sys.stderr.write("Recording.\n")
    text = json.dumps(asyncio.run(record()), indent=1, sort_keys=True)
    ANSWERS.write_text(text + "\n", "utf-8")
