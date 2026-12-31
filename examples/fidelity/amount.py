from decimal import Decimal


def total(amount: Decimal, increment: Decimal = Decimal("0.02")) -> Decimal:
    assert type(amount) is type(increment) is Decimal
    return amount + increment
