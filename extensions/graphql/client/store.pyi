from typing import TypedDict

class StockItem(TypedDict):
    name: str

def products(first: int = 1) -> list[StockItem]: ...
