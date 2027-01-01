from typing import Annotated


def calculate_shipping(
    weight: Annotated[float, "Packed weight in kilograms."],
    international: bool = False,
) -> Annotated[float, "Shipping cost in US dollars."]:
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
