from typing import Annotated

import hug


def shipping(weight: Annotated[float, hug.Range(ge=0)], rate: float = 1.25) -> float:
    return weight * rate
