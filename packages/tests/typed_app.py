"""What a type checker should see. mypy --strict passes only if each marked line is wrong."""

from typing import Annotated, assert_type

import hug


@hug.local
@hug.example(count=2).returns(4)
@hug.require(lambda count: count != 13, field="count", message="No.")
@hug.ensure(lambda result: result < 9)
def double(count: Annotated[int, hug.Range(ge=1)], *, name: str = "") -> int:
    return count * 2


@hug.local(text=True)
def other(count: int) -> str:
    return str(count)


assert_type(double(2), int)
assert_type(other(2), str)
double("x")  # type: ignore[arg-type]
main = hug.Command(double, result="print").main
assert_type(main(["2"]), int)
group = hug.Group()


@group.cli("add", result="silent")
def add(*, item: Annotated[str, hug.Option("-i")]) -> None: ...


@group.cli
def one() -> int:
    return 1


assert_type(one(), int)
assert_type(group.main([]), int)
group.include(hug.Group("inner", requires=lambda: True))
group.cli("x", resul="print")  # type: ignore[call-overload]
group.cmd("x")  # type: ignore[attr-defined]
hug.Group(requires=lambda request: True)  # type: ignore[arg-type,misc]
add(item="a")
add(itm="a")  # type: ignore[call-arg]
hug.Command(double, nonsense=1)  # type: ignore[call-arg]
print(hug.Commnd)  # type: ignore[attr-defined]
hug.describe(double)["inputs"]
hug.run_saved({"a": 1}, source="app:main")
