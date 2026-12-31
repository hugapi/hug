"""Exact arithmetic. The application chooses the precision and public errors."""

from decimal import Decimal, localcontext
from enum import StrEnum

import hug


class Operation(StrEnum):
    ADD = "add"
    PLUS = ADD
    DIVIDE = "divide"


@(
    hug.example(operation=Operation.PLUS, a=Decimal("0.1"), b=Decimal("0.2"))
    .named("Tenths")
    .returns(Decimal("0.3"))
)
@hug.example(
    operation=Operation.ADD, a=Decimal("12345678901234567890.01"), b=Decimal("0.02")
).returns(Decimal("12345678901234567890.03"))
@hug.example(
    operation=Operation.ADD, a=Decimal("-123456789012345678901234567890.1200")
).returns(Decimal("-123456789012345678901234567890.1200"))
@(
    hug.example(operation=Operation.DIVIDE, a=Decimal(10), b=Decimal(0))
    .named("Zero")
    .raises(hug.InputError, field="b", message="Choose a nonzero divisor.")
)
def calculate(
    operation: Operation, a: Decimal, b: Decimal = Decimal("0.00")
) -> Decimal:
    if type(a) is not Decimal or type(b) is not Decimal:
        raise TypeError
    with localcontext() as context:
        context.prec = 48
        if operation is Operation.ADD:
            return a + b
        if operation is not Operation.DIVIDE:
            raise TypeError
        if not b:
            raise hug.InputError("b", "Choose a nonzero divisor.")
        return a / b
