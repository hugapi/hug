"""An ordinary function with its rules beside it."""

from typing import Annotated, Literal

import hug


@hug.example(items=2, paper="plain").returns(6)
@hug.required_if("gift", field="message", message="Write a gift message.")
@hug.require(lambda items: items != 13, field="items", message="Not thirteen.")
@hug.ensure(lambda result: result < 100)
def wrap(
    *,
    items: Annotated[int, hug.Range(ge=1, le=50), "How many to wrap."],
    paper: Literal["plain", "gold"] = "plain",
    gift: bool = False,
    message: str = "",
) -> int:
    """Price a wrapping order."""
    return items * (5 if paper == "gold" else 3) + bool(message)
