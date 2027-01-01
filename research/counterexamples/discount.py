"""An intentionally faulty coupon for the counterexample experiment."""

from typing import Annotated

import hug


def discounted(cents: int) -> int:
    return cents - 10 if cents else 0


def affordable(cents, result):
    return 0 <= result <= cents


@hug.example(cents=100).returns(90)
@hug.ensure(affordable)
def price(cents: Annotated[int, hug.Range(ge=0, le=100)]) -> int:
    """Take ten cents off, without charging a negative price."""
    return discounted(cents)
