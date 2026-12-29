"""Run with uvicorn mounted:app --port 8000 from examples/inventory."""

import csv
import io

from inventory.items import Item, stockroom
from starlette.applications import Starlette
from starlette.routing import Mount

import hug
from hug.asgi import Application

# This fictional stockroom and its bearer token exist only for local use.
api = hug.API(__name__)
api.http.add_middleware(
    hug.middleware.CORSMiddleware(
        api,
        allow_origins=["http://localhost:5173"],
        allow_headers=["Authorization", "Content-Type", "X-Trace"],
        expose_headers=["X-Imported"],
    )
)
imports = hug.Group(
    title="Inventory imports",
    prefix="/inventory",
    requires=hug.auth.bearer(lambda token: "Ada" if token == "demo" else None),
)


@imports.post(
    "/import",
    max_body_size=128 * 1024,
    response_headers={"X-Imported": "Number of distinct products imported"},
)
def load_stock(file: hug.UploadFile) -> hug.Response[int]:
    """Import UTF-8 CSV rows of sku,stock without a header."""
    updates = {}
    try:
        for sku, stock in csv.reader(
            io.StringIO(file.read().decode("utf-8")), strict=True
        ):
            sku, stock = int(sku), int(stock)
            if not 0 < sku < 2**63 or not 0 <= stock < 2**63 or sku in updates:
                raise ValueError
            updates[sku] = Item(sku, stock, "Ada")
        if not updates:
            raise ValueError
    except (ValueError, csv.Error):
        raise hug.InputError(
            "file", "Use unique positive SKUs and nonnegative stock."
        ) from None
    stockroom.update(updates)
    return hug.Response(len(updates), headers={"X-Imported": str(len(updates))})


hug.mount(imports)
child = Application(api, host="127.0.0.1:8000", prefix="/tools")
app = Starlette(routes=[Mount("/tools", app=child)], lifespan=child.lifespan)
