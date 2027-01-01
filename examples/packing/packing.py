"""Plan boxes for an order. A command-line program that installs nothing else."""

from typing import Annotated, Literal

import hug

packing = hug.Group("packing", description="Plan boxes for an order.", version="0.1.0")


@packing.cli()
@hug.example(items=25).returns("3 medium boxes")
def boxes(
    items: Annotated[int, hug.Range(ge=1, le=10_000)],
    *,
    size: Literal["small", "medium", "large"] = "medium",
) -> str:
    """Say how many boxes the items need."""
    room = {"small": 4, "medium": 12, "large": 30}[size]
    count = -(-items // room)
    return f"{count} {size} {'box' if count == 1 else 'boxes'}"


@packing.cli()
@hug.require(
    lambda heaviest: heaviest <= 30, field="heaviest", message="Split this item."
)
def courier(*, heaviest: float) -> str:
    """Choose who carries a box of this weight in kilograms."""
    return "van" if heaviest > 10 else "bicycle"


main = packing.main

if __name__ == "__main__":
    main()
