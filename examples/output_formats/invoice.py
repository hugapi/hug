"""One invoice, two serializers and several independent human views."""

import csv
import io
import json
from dataclasses import dataclass
from decimal import Decimal

import hug


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str


@dataclass(frozen=True)
class Invoice:
    total: Money
    _margin: Money


@hug.output_format(Money, to="structured")
def _amount(value: Money) -> str:
    return f"{value.amount} {value.currency}"


@hug.output_format(to="text")
def _price(value: Money) -> str:
    return f"{value.currency} {value.amount}"


@hug.output_format(Money, to="csv")
def _cell(value: Money) -> str:
    return str(value.amount)


def invoice() -> Invoice:
    """Prepare a public invoice."""
    return Invoice(Money(Decimal("19.90"), "USD"), Money(Decimal("8.71"), "USD"))


def total() -> Money:
    """Read the total."""
    return invoice().total


@hug.override(total, Money, to="ui", interface="desktop")
def _desktop(value: Money) -> str:
    return f"Desktop total {value.amount} {value.currency}"


@hug.override(total, Money, to="ui", interface="web")
def _web(value: Money) -> str:
    return f"Web total {value.amount} {value.currency}"


def _csv(value):
    stream = io.StringIO()
    csv.writer(stream).writerow(hug.present(invoice, value, to="csv").values())
    return stream.getvalue()


if __name__ == "__main__":
    value = invoice()
    assert isinstance(value.total.amount, Decimal)
    print(json.dumps(hug.present(invoice, value)))
    print(_csv(value), end="")
    print(hug.present(total, value.total, to="text"))
