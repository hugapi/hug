"""Read stock through the configured, typed inventory service."""

from pathlib import Path
from typing import TYPE_CHECKING

import hug


def load_stock(product: int) -> int:
    if TYPE_CHECKING:
        import catalog
    else:
        catalog = hug.use("inventory", config=Path(__file__).with_name("services.toml"))
    return catalog.get_product(product)


@hug.inject(stock=load_stock)
def availability(stock: int) -> str:
    return f"{stock} available"
