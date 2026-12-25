from typing import Literal


def seed_trays(
    herbs: int,
    flowers: int = 0,
    *,
    tray: Literal["small", "large"] = "small",
    separate: bool = False,
) -> int:
    """Count trays for two crops. Small trays hold 12 and large trays hold 24."""
    capacity = {"small": 12, "large": 24}[tray]

    def count(seedlings):
        return (seedlings + capacity - 1) // capacity

    if separate:
        return count(herbs) + count(flowers)
    return count(herbs + flowers)
