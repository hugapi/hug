"""Run separately while inventory.py is serving on the default port."""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import store as catalog
else:
    import hug.use

    catalog = hug.use.GraphQL(
        "http://127.0.0.1:8000/graphql",
        interface=Path(__file__).with_name("store.pyi"),
        headers={"Authorization": "reader"},
    )

if __name__ == "__main__":
    print(catalog.products(first=2))
