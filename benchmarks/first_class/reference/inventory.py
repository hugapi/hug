import sqlite3
from contextlib import closing, contextmanager
from typing import Annotated

from fastapi import Body, FastAPI

app = FastAPI()


@contextmanager
def inventory():
    with closing(sqlite3.connect("stock.db")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS inventory (id INTEGER PRIMARY KEY, stock INTEGER)"
        )
        yield db


@app.post("/stock")
def update(stock: Annotated[int, Body(embed=True, ge=0)]) -> int:
    with inventory() as db:
        db.execute("INSERT OR REPLACE INTO inventory VALUES (1, ?)", (stock,))
    return stock


@app.get("/stock")
def read() -> int:
    with inventory() as db:
        row = db.execute("SELECT stock FROM inventory WHERE id = 1").fetchone()
        return row[0] if row else 0
