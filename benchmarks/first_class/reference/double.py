from typing import Annotated

import typer
from fastapi import FastAPI, Query

app = FastAPI()
LIMIT = 10


@app.get("/double")
def double(value: Annotated[int, Query(ge=0, le=LIMIT)]) -> int:
    return value * 2


def main(value: Annotated[int, typer.Argument(min=0, max=LIMIT)]):
    print(double(value))


if __name__ == "__main__":
    typer.run(main)
