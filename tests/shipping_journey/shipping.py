from typing import Literal

import hug


@hug.example(weight=-1).named("Negative").raises(ValueError)
def quote_shipping(
    weight: float,
    international: bool = False,
    service: Literal["Standard", "Express"] = "Standard",
    note: str | None = None,
) -> dict:
    """Calculate the cost of sending a parcel."""
    if weight < 0:
        raise ValueError("Weight cannot be negative.")
    if weight == 99:
        raise RuntimeError("Internal courier failure")
    cost = weight * (4.50 if international else 1.25)
    return {"cost": cost + (5 if service == "Express" else 0), "note": note}
