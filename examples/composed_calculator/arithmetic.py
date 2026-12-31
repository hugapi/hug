"""Try hug run arithmetic.py add 2 3 or hug dev arithmetic.py."""

from decimal import Decimal

import hug


@hug.cli()
@hug.get("/add")
def add(a: Decimal, b: Decimal) -> Decimal:
    return a + b


@hug.cli()
@hug.get("/subtract")
def subtract(a: Decimal, b: Decimal) -> Decimal:
    return a - b


@hug.cli()
@hug.get("/multiply")
def multiply(a: Decimal, b: Decimal) -> Decimal:
    return a * b


@hug.cli()
@hug.get("/divide")
def divide(a: Decimal, b: Decimal) -> Decimal:
    if not b:
        raise hug.InputError("b", "Choose a nonzero divisor.")
    return a / b
