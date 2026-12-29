from typing import Annotated

from fastapi import APIRouter, Body, FastAPI, HTTPException, Response

app = FastAPI()
router = APIRouter(prefix="/shelves/{shelf}/items")
items = {}


@router.post("", status_code=201)
def create(
    shelf: int,
    item: Annotated[int, Body()],
    title: Annotated[str, Body()],
    response: Response,
):
    if (shelf, item) in items:
        raise HTTPException(409)
    items[shelf, item] = title
    response.headers["Location"] = f"/shelves/{shelf}/items/{item}"
    return title


@router.get("/{item}")
def read(shelf: int, item: int):
    if (shelf, item) not in items:
        raise HTTPException(404)
    return items[shelf, item]


@router.put("/{item}")
def replace(shelf: int, item: int, title: Annotated[str, Body(embed=True)]):
    if (shelf, item) not in items:
        raise HTTPException(404)
    items[shelf, item] = title
    return title


@router.delete("/{item}", status_code=204)
def delete(shelf: int, item: int):
    if items.pop((shelf, item), None) is None:
        raise HTTPException(404)


app.include_router(router)
