"""Print price labels for a bilingual market stall. No currency conversion."""

import re
from decimal import Decimal
from typing import Literal

import hug


def price_label(
    amount: str,
    currency: Literal["USD", "EUR", "GBP"] = "USD",
    locale: Literal["en_US", "de_DE", "fr_FR"] = "en_US",
) -> str:
    """Format one price in the selected language without changing its value."""
    from babel.numbers import format_currency

    amount = amount.strip()
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", amount):
        raise hug.InputError(
            "amount", "Enter up to nine digits and optional cents, like 12.50."
        )
    return format_currency(Decimal(amount), currency, locale=locale)
