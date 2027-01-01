"""Install the inventory command or mount the same application's HTTP routes."""

from typing import Annotated

import hug

from .items import items

users = hug.Group("users")


@users.cli("list", aliases=["ls"], output="json")
def list_users(
    status: Annotated[str, hug.Option("-s", help="Filter by status")] = "all",
) -> list[str]:
    """List the fictional inventory team."""
    team = {"Ada": "active", "Lin": "inactive"}
    return [name for name, state in team.items() if status in ("all", state)]


app = hug.Group(title="Inventory", version="0.1.0")
app.include(items)
app.include(users)
main = app.main
