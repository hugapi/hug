import hug


@hug.example(weight=10).named("Domestic").returns(12.5)
@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=0).named("Empty").returns(0)
@hug.example(weight=-1).named("Negative").raises(ValueError)
def quote_shipping(weight: float, international: bool = False):
    """Calculate shipping for a parcel weighing zero kilograms or more."""
    if weight < 0:
        raise ValueError("Weight cannot be negative.")
    return weight * (4.50 if international else 1.25)
