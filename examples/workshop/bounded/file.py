from typing import Annotated, Literal

import hug

Positive = Annotated[int, hug.Range(ge=1)]


@hug.example(task="Sand", quantity=3).named("Birch").returns("Workshop · Sand × 3")
def ticket(task: Literal["Cut", "Sand", "Paint"], quantity: Positive = 1):
    return f"Workshop · {task} × {quantity}"
