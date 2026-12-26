from typing import Literal


def ticket(task: Literal["Cut", "Sand", "Paint"], quantity: int = 1):
    return f"Workshop · {task} × {quantity}"
