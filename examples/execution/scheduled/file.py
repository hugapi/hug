from typing import Literal


def checklist(station: Literal["Saw", "Lathe"]):
    """Print a workshop reminder. A repeat simply prints it again."""
    print(f"Check the tool count at the {station} station.")
