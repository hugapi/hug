from decimal import Decimal
from typing import TypedDict
from uuid import UUID

class Line(TypedDict):
    item: UUID
    price: Decimal
    quantity: int

class Receipt(TypedDict):
    lines: list[Line]
    total: Decimal

def quote(lines: list[Line]) -> Receipt: ...
