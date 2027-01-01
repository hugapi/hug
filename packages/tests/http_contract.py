"""What HTTP answers, recorded once. hug-dev and hug-http alone must both agree.

`python http_contract.py` writes http_answers.json again with the installed
implementation. Do that with hug-dev, and only for a change that is meant.
"""

import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal

import hug

ANSWERS = Path(__file__).with_name("http_answers.json")
JSON = {"content-type": "application/json"}
FORM = {"content-type": "application/x-www-form-urlencoded"}


def no():
    return False


def broken():
    raise RuntimeError("private")


def known(request):
    return request.get_header("X-Key") == "k"


@dataclass
class Item:
    sku: str
    count: int
    _revision: int = 1


@dataclass
class Box:
    item: Item
    spare: Item | None = None


class Size(Enum):
    SMALL = "small"


class Level(Enum):
    LOW = 1


app = hug.Group(version="1.2", description="Orders.")


@app.get("/items/{sku}")
def item(sku: int, size: Annotated[int, hug.Range(ge=1, le=5)] = 1) -> Item:
    """Read one item.

    More about it.
    """
    return Item(str(sku), size, 2)


@app.get("/items/new")
def new() -> str:
    return "new"


@app.get("/text/{x}")
def text(x: str) -> str:
    return x


@app.get("/list")
def many(
    tag: list[str],
    day: date = date(2027, 1, 2),
    mode: Literal["a", "b"] = "a",
    loud: bool = False,
    ratio: float = 1.0,
) -> list[str]:
    return [*tag, str(day), mode, str(loud), str(ratio)]


@app.get("/more")
def more(
    a: int = 1,
    l: list[int] | None = None,
    o: int | None = None,
    d: datetime | None = None,
    t: time | None = None,
    m: Annotated[str, hug.Length(max=3)] = "a",
    e: Annotated[str, hug.Email()] = "a@b.co",
    w: Annotated[str, hug.NonEmpty()] = "w",
) -> str:
    return repr((a, l, o, d, t, m, e, w))


@app.post("/orders", status=201)
def order(item: str, count: int, note: str | None = None) -> dict[str, int]:
    return {item: count}


@app.put("/orders/{n}", tags=["change"], summary="Change it", operation_id="change")
def change(n: int, count: int, d: datetime | None = None) -> int:
    return n * count


@app.delete("/orders/{n}", status=204)
def remove(n: int) -> None: ...


@app.post("/types", max_body_size=2000)
def types(
    a: int,
    f: float = 1.0,
    s: str = "",
    b: bool = False,
    l: list[int] | None = None,
    o: int | None = None,
    d: datetime | None = None,
    t: time | None = None,
) -> str:
    return repr((a, f, s, b, l, o, d, t))


@app.post("/lists")
def lists(a: list[str], b: list[int] | None = None, c: Literal["x", "y"] = "x") -> str:
    return repr((a, b, c))


@app.get("/no", requires=no)
def denied(a: int = 1) -> str:
    return "x"


@app.post("/no", requires=no)
def denied_body(a: int) -> int:
    return a


@app.get("/broken", requires=broken)
def unasked() -> str:
    return "x"


@app.get("/key", requires=known)
def key_holder() -> str:
    return "in"


@app.get("/busy")
def busy() -> str:
    raise hug.Busy


@app.get("/busy-talk")
def busy_talk() -> str:
    raise hug.Busy("private")


@app.get("/fail")
def fail() -> str:
    raise RuntimeError("private")


@app.get("/perm")
def perm() -> str:
    raise PermissionError("private")


@app.get("/field")
def field(a: int) -> int:
    raise hug.InputError("a", "Taken.")


@app.get("/field-unknown")
def field_unknown(a: int = 1) -> int:
    raise hug.InputError("b", "Taken.")


@app.post("/rule")
@hug.require(lambda a, b: a < b, field="b", message="Use a larger b.")
@hug.ensure(lambda result: result < 10)
def rule(a: int, b: int) -> int:
    return a + b


@app.head("/head")
def head(a: int = 1) -> int:
    return a


@app.options("/choices")
def choices() -> int:
    return 1


@app.get("/slash/")
def slash(a: int = 1) -> int:
    return a


@app.get("/gone", status=204)
def gone() -> None: ...


@app.get("/gone-wrong", status=204)
def gone_wrong() -> int:
    return 1


inner = hug.Group("inner", prefix="/in", requires=no, tags=["t"])
inner.get("/x", deprecated=True)(new)
app.include(inner, prefix="/pre")
strict = hug.Group("strict", validation_status=422)
strict.get("/strict")(field)
app.include(strict)

RESULTS = {
    "large": (int, 2**70),
    "date": (date, date(2027, 1, 2)),
    "aware": (datetime, datetime(2027, 1, 2, 3, 4, tzinfo=UTC)),
    "local": (datetime, datetime(2027, 1, 2, 3, 4)),
    "time": (time, time(3, 4)),
    "pair": (tuple[int, str], (1, "a")),
    "enum": (Size, Size.SMALL),
    "keys": (Any, {1: 2}),
    "any": (Any, {"z": 1, "a": [{"_x": 1, "y": None}], "t": (1, 2)}),
    "union": (int | str, "q"),
    "none": (str | None, None),
    "null": (None, None),
    "not-null": (None, 5),
    "wrong": (int, "x"),
    "bool": (int, True),
    "number": (float, 1.5),
    "whole": (float, 3),
    "whole-list": (list[float], [1, 2.5]),
    "whole-maybe": (float | None, 3),
    "whole-either": (int | float, 3),
    "whole-nested": (dict[str, float], {"a": 3}),
    "whole-large": (float, 10**400),
    "whole-bool": (float, True),
    "endless": (float, float("inf")),
    "utf8": (str, "\u00e9"),
    "half": (str, "\ud800"),
    "nested": (Box, Box(Item("1", 2))),
    "records": (list[Item], [Item("1", 2)]),
    "path": (Path, Path("/a")),
    "set": (set[int], {1}),
    "page": (hug.Page[Item], hug.Page([Item("1", 2)], next_cursor="more")),
    "switch": (Literal[True], True),
    "numbers": (Literal[1, 2], 2),
    "time-aware": (time, time(3, 4, tzinfo=UTC)),
    "time-fold": (time, time(3, 4, fold=1)),
    "any-aware": (Any, datetime(2027, 1, 2, 3, 4, tzinfo=UTC)),
    "any-local": (Any, [datetime(2027, 1, 2, 3, 4)]),
    "any-date": (Any, date(2027, 1, 2)),
    "any-time": (dict[str, Any], {"a": time(3, 4)}),
    "any-path": (Any, Path("/a")),
    "any-set": (Any, {1}),
    "any-enum": (Any, Size.SMALL),
    "any-level": (Any, Level.LOW),
    "page-any": (Any, hug.Page([Item("1", 2)])),
}


def result(name):
    hint, value = RESULTS[name]

    def give():
        return value

    give.__annotations__["return"] = hint
    give.__name__ = f"give_{name.replace('-', '_')}"
    app.get(f"/results/{name}")(give)


for name in RESULTS:
    result(name)

REPEATED = [("content-type", "application/json"), ("x-a", "1"), ("X-A", "1")]
TYPED = [("content-type", "application/json"), ("Content-Type", "text/plain")]
CALLER = [("authorization", "a"), ("Authorization", "a")]
LARGE = b'{"item":"' + b"a" * 70000 + b'","count":2}'


def posts(path, headers, *bodies):
    return [("POST", path, headers, body) for body in bodies]


def gets(path, *ends):
    return [("GET", path + end, {}, b"") for end in ends]


REQUESTS = [
    *gets("/items/7", "", "?size=9", "?sku=3", "?size=1&size=2", "?extra=2", "/"),
    *gets("/items/", "x", "", "a%2Fb", "new", "new/", "7/", "7//", "%31"),
    *gets("/text/", "a%20b", "%C3%A9", "%5C", "%25", "..", ".", "...", "%0A"),
    *gets("/text/", "%C2%80", "%ff", "a%252", "%2E%2E", "~", "a+b", "%00"),
    *gets("", "/nowhere", "/", "/%zz", "/Items/7", "/slash", "/slash?a=3"),
    ("HEAD", "/items/7", {}, b""),
    ("HEAD", "/head", {}, b""),
    ("OPTIONS", "/items/7", {}, b""),
    ("OPTIONS", "/choices", {}, b""),
    ("POST", "/items/7", JSON, b"{}"),
    ("PATCH", "/orders/3", JSON, b"{}"),
    ("TRACE", "/orders/3", {}, b""),
    ("POST", "/orders/", JSON, b"{}"),
    *gets("/list?", "tag=a&tag=b", "", "tag=a&day=2027-02-30", "tag=%ff", "tag="),
    *gets("/list?tag=a", "&mode=c&loud=maybe&ratio=x", "&loud=yes&ratio=2"),
    *gets("/list?tag=a", "&loud=", "&ratio=inf", "&ratio=nan", "&ratio=1e400"),
    *gets("/more?a=", "9223372036854775808", "-9223372036854775809", "+5", "%205"),
    *gets("/more?", "a=1_0", "l=1&l=x", "l=", "o=", "m=abcd", "a", "a&l=2", "=1"),
    *gets("/more?", "A=1", "a=1&", "a=x&l=y&zz=1&aa=2", "t=03:04", "t=x", "d=x"),
    *gets("/more?d=", "2027-01-02T03:04:05Z", "2027-01-02T03:04", "2027-01-02"),
    *gets("/more?d=", "2027-01-02%2003:04:05", "2027-01-02T03:04:05%2B02:00"),
    *gets("/more?", "a=x&d=x", "e=x", "e=c@d.co", "w=%20", "l=2&l=3"),
    *posts("/orders", JSON, b'{"item":"tea","count":2}', b"[", b"[]", b"", b"\xff"),
    *posts("/orders", JSON, b'{"item":"tea","count":"2"}', b'{"item":"tea"}', LARGE),
    *posts("/orders", JSON, b'{"item":"tea","count":2,"x":1}', b" "),
    *posts("/orders", JSON, b'{"item":1,"count":2.0}', b'{"item":"a","item":"b"}'),
    *posts("/orders", JSON, b'{"item":"tea","count":2,"note":null}'),
    *posts("/orders", {}, b'{"item":"tea","count":2}'),
    *posts("/orders", {"content-type": "text/plain"}, b"x"),
    *posts("/orders", {"content-type": "application/vnd.x+json"}, b'{"item":"tea"}'),
    *posts("/orders", {"content-type": "application/json; charset=utf-8"}, b"{}"),
    *posts("/orders", FORM, b"item=tea&count=3", b"item=tea&count=3&item=b"),
    *posts("/orders?count=2", JSON, b'{"item":"tea"}', b'{"item":"tea","count":2}'),
    *posts("/orders?item=t&count=2", {}, b""),
    *posts("/orders?item=t&item=u", {}, b""),
    *posts("/orders?zz=1", JSON, b'{"yy":1}'),
    ("PUT", "/orders/3", JSON, b'{"count":4}'),
    ("PUT", "/orders/3", JSON, b'{"count":4,"n":1}'),
    ("PUT", "/orders/3", JSON, b'{"count":4,"d":"x"}'),
    ("PUT", "/orders/3", JSON, b'{"count":4,"d":5}'),
    ("PUT", "/orders/z", JSON, b'{"zz":4}'),
    ("PUT", "/orders/3?n=3", JSON, b'{"count":4}'),
    ("DELETE", "/orders/3", {}, b""),
    ("DELETE", "/orders/3", JSON, b"{}"),
    *posts("/types", JSON, b'{"a":9223372036854775808}', b'{"a":1e2}', b'{"a":true}'),
    *posts("/types", JSON, b'{"a":1,"f":2}', b'{"a":1,"f":1e400}', b'{"a":null}'),
    *posts("/types", JSON, b'{"a":1,"b":"yes"}', b'{"a":1,"l":[1,"2"]}'),
    *posts("/types", JSON, b'{"a":1,"l":null}', b'{"a":1,"o":"x"}', b'{"a":1} x'),
    *posts("/types", JSON, b'{"a":1,"d":"2027-01-02T03:04:05Z"}', b'{"a":NaN}'),
    *posts("/types", JSON, b'{"a":1,"t":"x","d":"y","zz":1,"f":"q"}', b' {"a":1} '),
    *posts("/types", JSON, b'{"a":1,"s":"\\ud800"}', b'{"a":1,"x.y":2}'),
    *posts("/types", JSON, b'\xef\xbb\xbf{"a":1}', b'{"a":1,"f":"inf"}'),
    *posts("/types", JSON, b'{"a":1,"l":' + str([1] * 200).encode() + b"}"),
    *posts("/types", JSON, b'{"a":1,"s":"' + b"a" * 2000 + b'"}'),
    *posts("/types", FORM, b"a=1&b=on&f=inf&l=1&l=2", b"a=1&a=2", b"a=", b"a=1&o="),
    *posts("/types", FORM, b"a=1&zz=", b"a=%ff", b""),
    *posts("/lists", JSON, b'{"a":["x"]}', b'{"a":"x"}', b'{"a":[1]}', b'{"a":null}'),
    *posts("/lists", JSON, b'{"a":[]}', b'{"a":["x"],"b":5}', b'{"a":["x"],"b":[]}'),
    *posts("/lists", JSON, b'{"a":[],"c":1}', b'{"a":[],"c":"z"}', b'{"a":[],"c":"y"}'),
    *posts(
        "/lists", JSON, b'{"a":' + str(["a"] * 129).replace("'", '"').encode() + b"}"
    ),
    *gets("/no", "", "?bad=1", "?a=1&a=2"),
    ("GET", "/no", {}, b"z"),
    *posts("/no", {}, b"x"),
    *posts("/no", JSON, b"[", b'{"a":"x"}', b'{"a":1e400}', b"a" * 70000),
    *posts("/no", FORM, b"a=1&a=2"),
    *gets("/", "broken", "key", "busy", "busy-talk", "fail", "perm", "field?a=1"),
    ("GET", "/key", {"X-Key": "k"}, b""),
    *gets("/", "field-unknown", "gone", "gone-wrong", "pre/in/x", "in/x"),
    *gets("/", "strict?a=1", "strict?a=z", "strict"),
    *posts("/rule", JSON, b'{"a":2,"b":1}', b'{"a":2,"b":30}', b'{"a":2,"b":3}'),
    *gets("/results/", *RESULTS),
    *posts("/orders", JSON, b'{"item":{"a.b":1},"count":2}'),
    *posts("/orders", JSON, b'{"count":2,"item":' + b"1" * 5000 + b"}"),
    *posts("/types", JSON, b'{"a":1,"l":[{"a.b":1}]}'),
    # A header that stands twice matters to a check, and these two always do.
    *posts("/orders", REPEATED, b'{"item":"tea","count":2}'),
    *posts("/orders", TYPED, b'{"item":"tea","count":2}', b""),
    *posts("/orders", CALLER, b"", b"["),
    *posts("/no", REPEATED, b'{"a":1}', b"["),
    ("GET", "/key", [("x-key", "k"), ("x-key", "k")], b""),
    ("GET", "/key", [("x-key", "k"), ("x-b", "1"), ("x-b", "2")], b""),
    ("GET", "/key", [("x-key", "k"), ("x-b", "1"), ("x-c", "1")], b""),
    ("GET", "/list?tag=a", CALLER, b""),
    ("GET", "/list?tag=a", TYPED, b""),
    ("GET", "/nowhere", TYPED, b""),
    ("GET", "/nowhere", CALLER, b""),
]


def shown(body):
    """JSON as data, since the order of names means nothing."""
    try:
        return json.loads(body)
    except ValueError:
        return body.decode()


def answers(client):
    found = {}
    for method, path, headers, body in REQUESTS:
        if isinstance(headers, dict):
            about = headers.get("content-type", "")
        else:
            about = ", ".join(f"{name}: {value}" for name, value in headers)
        label = f"{method} {path} {about} {body[:60]!r}"
        with redirect_stderr(io.StringIO()):
            got = client.request(method, path, headers=headers, content=body)
        fields = {name.lower(): value for name, value in got.headers.items()}
        found[label] = [got.status_code, fields, shown(got.content)]
    return found


def record():
    with redirect_stdout(io.StringIO()):
        client = hug.TestClient(app).__enter__()
    try:
        return {"answers": answers(client), "openapi": app.openapi()}
    finally:
        client.__exit__(None, None, None)


if __name__ == "__main__":
    sys.stderr.write("Recording.\n")
    ANSWERS.write_text(json.dumps(record(), indent=1, sort_keys=True) + "\n", "utf-8")
