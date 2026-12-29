"""A synthetic shop. Send the demonstration label 'reader' as Authorization."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

from hug_graphql import ID, Batch, page

import hug


def member(request):
    if request.authorization != "reader":
        raise PermissionError
    return "reader"


@dataclass
class Product:
    id: ID
    name: str
    _cost: int


@dataclass
class Review:
    stars: int


async def fetch_reviews(keys):
    return {key: [Review(1 + int(key[1]) % 5)] for key in keys}


by_product = Batch(fetch_reviews)


@hug.get("/ready")
def ready() -> bool:
    return True


@hug.graphql.query(provide={"_actor": member})
def products(_actor, first: int = 25, after: int = 0) -> list[Product]:
    return page(
        [Product(ID(str(i)), f"Box {i}", i) for i in range(100)],
        first=first,
        after=after,
    )


@hug.graphql.field(Product, provide={"_actor": member})
async def reviews(product: Product, _actor) -> list[Review]:
    return await by_product((_actor, product.id))


@hug.graphql.subscription(provide={"_actor": member})
async def stock(_actor) -> AsyncIterator[int]:
    for count in range(3):
        yield count
        await asyncio.sleep(0.2)
