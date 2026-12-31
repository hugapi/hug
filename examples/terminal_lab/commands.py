"""Run hug tui commands.py. Selecting a form never runs its command."""

import hug


@hug.cli()
@hug.tui()
def distance(km: float) -> str:
    """Convert a trail distance to miles."""
    return f"{km * 0.621371:.2f} miles"


@hug.cli()
@hug.tui()
def supplies(walkers: int, days: int) -> int:
    """Count packed lunches."""
    return walkers * days
