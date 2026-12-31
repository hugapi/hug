"""Use explicit wire cases for types outside scalar decorator syntax."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

import hug


@dataclass
class Price:
    amount: Decimal
    _memo: str = "internal"


@dataclass
class Parcel:
    price: Price
    arrival: date


def delivery(parcel: Parcel) -> str:
    if (
        type(parcel) is not Parcel
        or type(parcel.price) is not Price
        or type(parcel.price.amount) is not Decimal
        or type(parcel.arrival) is not date
    ):
        raise TypeError
    return f"{parcel.arrival} {parcel.price.amount}"


def identify(item: UUID, start: datetime) -> str:
    if (
        type(item) is not UUID
        or type(start) is not datetime
        or start.tzinfo is not None
    ):
        raise TypeError
    return f"{item} {start}"


def order(tags: list[str], count: Annotated[int, hug.Range(ge=1, le=3)]) -> str:
    if (
        type(tags) is not list
        or type(count) is not int
        or any(type(tag) is not str for tag in tags)
    ):
        raise TypeError
    return f"{count} " + "|".join(tags)
