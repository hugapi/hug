"""A fictional, process-local inventory. The application owns access decisions."""

from dataclasses import dataclass
from typing import Annotated

import hug


@dataclass(frozen=True)
class Item:
    sku: int
    stock: int
    _editor: str


@dataclass(frozen=True)
class Problem:
    detail: str


def identify(request):
    if request.authorization != "Bearer demo":
        raise PermissionError
    return "Ada"


def local_editor(request):
    """This command only edits the fictional process-local stockroom."""
    return "Local editor"


items = hug.Group(
    "items", prefix="/items", tags=["Stock"], provide={"_actor": identify}
)
stockroom: dict[int, Item] = {}
bearer = {"Demo": {"type": "http", "scheme": "bearer"}}


@items.cli("show", provide={"_actor": local_editor}, output="json")
@items.get("/{sku}", responses={404: Problem}, security=bearer)
def read(sku: int, *, _actor) -> Item | hug.Response[Problem]:
    """Read the current stock."""
    if sku not in stockroom:
        return hug.Response(Problem("Unknown item"), status=404)
    return stockroom[sku]


@items.cli("set", provide={"_actor": local_editor}, output="json")
@items.put(
    "/{sku}",
    status=201,
    response_headers={"Location": "Address of the new item"},
    responses={200: Item},
    security=bearer,
)
def replace(
    sku: int, stock: Annotated[int, hug.Range(ge=0)], *, _actor
) -> hug.Response[Item]:
    """Create an item or replace its stock."""
    created = sku not in stockroom
    item = Item(sku, stock, _actor)
    stockroom[sku] = item
    return hug.Response(
        item, status=201 if created else 200, headers={"Location": f"/items/{sku}"}
    )


@items.delete("/{sku}", status=204, security=bearer)
def remove(sku: int, *, _actor) -> None:
    """Remove the item if present."""
    stockroom.pop(sku, None)
