"""Public quote operation shared by HTTP and MCP."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

__all__ = ["quote"]


@dataclass
class Line:
    item: UUID
    price: Decimal
    quantity: int


@dataclass
class Receipt:
    lines: list[Line]
    total: Decimal
    _internal: str = "warehouse"


def quote(lines: list[Line]) -> Receipt:
    return Receipt(
        lines, sum((line.price * line.quantity for line in lines), Decimal(0))
    )
