from typing import TYPE_CHECKING

import hug

if TYPE_CHECKING:
    import catalog as inventory
else:
    inventory = hug.use("inventory", config="services.toml")

print(inventory.get_product(42))
print(inventory.reserve(42, quantity=3))
