from typing import Annotated

import hug

Nonnegative = Annotated[float, hug.Range(ge=0)]


@hug.example(weight=0).named("Empty").returns(0)
@hug.example(weight=10).named("Domestic").returns(12.5)
@hug.example(weight=10, international=True).named("International").returns(45)
def quote_shipping(weight: Nonnegative, international: bool = False) -> Nonnegative:
    """Quote a parcel by weight in kilograms."""
    return weight * (4.50 if international else 1.25)
