from typing import Literal


def calculate_shipping(
    weight: float,
    international: bool = False,
    *,
    speed: Literal["standard", "express"] = "standard",
) -> float:
    """Calculate the cost of shipping a package."""
    base = weight * (4.50 if international else 1.25)
    return base + (8 if speed == "express" else 0)
