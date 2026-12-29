"""Issue or cancel a demonstration invoice."""


def create(amount: float) -> float:
    """Return the amount recorded on the invoice."""
    return amount


def cancel(number: int) -> str:
    return f"Cancelled invoice {number}"
